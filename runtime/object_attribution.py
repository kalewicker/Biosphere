"""Detector-relative outcomes for matched, periodic Life trajectories."""

from functools import lru_cache

from science.specimens.detectors import components, margin, matches, templates, track

from .plan import digest, require


@lru_cache(maxsize=1)
def detector(kind, w, h):
    if kind == "component":
        return lambda sites: components(sites, w, h)
    # Obtain the same phase family as E10, then translate on the actual trace grid.
    from science.specimens.worlds import L, N, life

    seed = bytes([i % N, i // N] in L[kind] for i in range(N * N))
    phases = life(seed, 3 if kind == "glider" else 1, None)
    patterns = [{i // N * w + i % N for i, x in enumerate(frame) if x} for frame in phases]
    bank = templates({kind: patterns}, w, h)
    return lambda sites: matches(sites, bank)


def history(frames, kind, w, h):
    masks = ({i for i, x in enumerate(frame) if x} for frame in frames)
    return track(kind, masks, detector(kind, w, h))


def follow(node, frame, back=False):
    """Check uniqueness at both ends, including the cross-arm edit boundary."""
    src, dst = ("parents", "children") if back else ("children", "parents")
    links = node[src]
    if len(links) != 1:
        return None, "gap" if not links else ("merge" if back else "split")
    other = next(n for n in frame["nodes"] if n["id"] == links[0]["id"])
    if len(other[dst]) != 1:
        return None, "split" if back else "merge"
    return other, None


def footprint(node):
    return {"kind": node["kind"], "sites": node["sites"]}


def select(params, frames, start, site, kind, endpoint, events, versions):
    w, h = params["width"], params["height"]
    require(params["boundary"] == "periodic", "E10 object detection requires a periodic grid")
    require(
        w * h <= 1024 and (kind == "component" or min(w, h) >= 6), "unsupported detector grid size"
    )
    end = start + len(frames) - 1
    observations = history(frames if endpoint != "presence" else frames[-1:], kind, w, h)
    hits = [n for n in observations[-1]["nodes"] if site in n["sites"]]
    require(len(hits) == 1, "choose a site in exactly one detection of the requested kind")
    node = hits[0]
    reference = [footprint(node)]
    for frame in reversed(observations[:-1]):
        node, reason = follow(node, frame, back=True)
        require(
            node is not None, f"control track interrupted by {reason}, use presence or a later tick"
        )
        reference.append(footprint(node))
    reference.reverse()
    # Also include empty neighbors. Turning one on can merge objects or invalidate isolation.
    roots = set()
    for tick, obs in enumerate(reference, end - len(reference) + 1):
        roots.update(versions[tick, j] for j in margin(obs["sites"], w, h))
    members = roots.copy()
    for i in range(max(roots), -1, -1):
        if i in members and events[i]["key"][0] > start:
            members.update(r[0] for r in events[i]["reads"] if r is not None)
    return {
        "object": kind,
        "detector": "components-v1" if kind == "component" else "template-v1",
        "endpoint": endpoint,
        "width": w,
        "height": h,
        "reference": reference,
        "object_id": digest(
            [kind, end, [events[versions[end, j]]["id"] for j in reference[-1]["sites"]]]
        ),
        "slice_roots": len(roots),
    }, members


def observer(plan, initial):
    target = plan["target"]
    kind, endpoint = target["object"], target["endpoint"]
    w, h = target["width"], target["height"]
    size = w * h
    reference = target["reference"]

    def evaluate(raw):
        if endpoint == "presence":
            last = history([raw[-size:]], kind, w, h)[0]
            exact = any(footprint(n) == reference[-1] for n in last["nodes"])
            return [(target["tick"], int(exact))], {"exact_endpoint": exact}
        # Frame zero here is the intact pre-edit observation. The next frame
        # is the post-edit state at the same tick, followed by ordinary updates.
        frames = [initial] + [raw[i : i + size] for i in range(0, len(raw), size)]
        observed = history(frames, kind, w, h)
        node = next(n for n in observed[0]["nodes"] if footprint(n) == reference[0])
        broken = None
        series = []
        mismatches = []
        overlap = []
        for tick, (frame, expected) in enumerate(
            zip(observed[1:], reference, strict=True), plan["at"]
        ):
            if node is not None:
                prior = node
                node, reason = follow(prior, frame)
                if reason:
                    broken = {"tick": tick, "reason": reason}
                else:
                    overlap.append(prior["children"][0]["iou"])
            exact = any(footprint(n) == expected for n in frame["nodes"])
            if not exact:
                mismatches.append(tick)
            linked = node is not None and footprint(node) == expected
            series.append((tick, int(node is not None if endpoint == "persistence" else linked)))
        return series, {
            "first_break": broken,
            "link_iou": overlap,
            "footprint_mismatch_ticks": mismatches,
            "exact_endpoint": exact,
            "linked_endpoint": linked,
            "tracked_endpoint": footprint(node) if node is not None else None,
        }

    return evaluate
