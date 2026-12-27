"""Paired, CPU-only H2 continuations over verified native birth manifests."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from functools import partial

from .event_rng import Stream, word
from .plan import digest, encode, integer, require

DOMAIN = "h2.priority"
FORMAT = "biosphere.h2.lineage.v2"


def children(parent):
    event = digest(["double_live.v1", parent, 0, 0])
    for slot in (0, 1):
        yield {
            "event": event,
            "parent": parent,
            "slot": slot,
            "birth_id": digest(["birth.v2", event, slot])[:32],
        }


def root_id(nodes):
    return digest(["hypergraph.ordered.v1", "initial", 0, nodes])[:32]


def correspondence(events):
    """Join v1 replay lifetime IDs to the stable H2 keys without changing old records."""
    mapping = {}
    for event in events:
        writes = event["writes"]
        if event["key"][1] == "init":
            mapping[writes[0]["entity"]] = root_id(writes[0]["value"])
        else:
            parent = mapping[event["key"][2]]
            for w, child in zip(writes, children(parent), strict=True):
                mapping[w["entity"]] = child["birth_id"]
    return mapping


def source(args):
    from .provenance import read, replay

    kind, job, _, ref, out, ev, _ = replay(args.bin / "biosphere-trace", args.campaign, args.run)
    require(
        kind == "hg"
        and ev["rule"] == "double_live"
        and ev.get("manifest_version") == 2
        and ev.get("lineage") == "complete",
        "requires a complete H2 v2 lineage",
    )
    require(args.batch in ev["checkpoints"], "fork batch must be a committed checkpoint")
    require(
        args.batch < args.through <= ev["end"], "need a later batch within the recorded horizon"
    )
    nodes = job["model"]["initial"]["edges"][0]["nodes"]
    live = [root_id(nodes)]
    frames = {}
    seen = set()
    for t in range(args.through + 1):
        if t:
            live = [child["birth_id"] for parent in live for child in children(parent)]
        require(len(set(live)) == len(live) and seen.isdisjoint(live), "duplicate H2 birth")
        seen.update(live)
        if t in ev["checkpoints"]:
            marker = read(out / f"{t}.manifest.json")
            require(
                marker["birth_ids"] == live and marker["birth_sha256"] == digest(live),
                "invalid birth frontier",
            )
        if t >= args.batch:
            frames[t] = live
    return job["seed"], ref, frames


def priorities(seed, parent):
    rows = list(children(parent))
    for row in rows:
        row["priority"] = f"{word(seed, DOMAIN, row['birth_id']):016x}"
    return rows


def step(live, seed, keep, target=None, apply=False, *, pool=None):
    # Map retains native parent order for checkpoint comparison. Worker identity
    # and completion order never enter the address or the admission sort.
    dispatch = map if pool is None else pool.map
    groups = dispatch(partial(priorities, seed), live)
    candidates = [child for group in groups for child in group]
    require(len({c["birth_id"] for c in candidates}) == len(candidates), "duplicate candidate")
    if target is not None:
        require(any(c["birth_id"] == target for c in candidates), "unknown suppression target")
    eligible = [c for c in candidates if not (apply and c["birth_id"] == target)]
    selected = {
        c["birth_id"] for c in sorted(eligible, key=lambda c: (c["priority"], c["birth_id"]))[:keep]
    }
    next_live = []
    for c in candidates:
        birth = c["birth_id"]
        c["accepted"] = birth in selected
        if c["accepted"]:
            next_live.append(birth)
    return next_live, candidates


def compare(control, treated, initial):
    # Compare by parent and output slot first. Joining on child IDs alone
    # would silently drop a candidate whose ID drifted.
    shared = 0
    previous = [initial, initial]
    for a, b in zip(control, treated, strict=True):
        require(a["batch"] == b["batch"], "different clocks")
        maps = []
        for index, row in enumerate((a, b)):
            candidates = row["candidates"]
            by_slot = {(c["parent"], c["slot"]): c for c in candidates}
            expected = {(p, k) for p in previous[index] for k in (0, 1)}
            require(
                set(by_slot) == expected and len(by_slot) == len(candidates),
                "missing or duplicate candidate",
            )
            previous[index] = [c["birth_id"] for c in candidates if c["accepted"]]
            require(row["birth_sha256"] == digest(previous[index]), "frontier drift")
            maps.append(by_slot)
        left, right = maps
        for address in left.keys() & right.keys():
            require(
                all(
                    left[address][k] == right[address][k] for k in ("event", "birth_id", "priority")
                ),
                "shared draw drift",
            )
            shared += 1
    return shared


def experiment(seed, frames, keep, suppress, *, threads=1, observer_sample=0):
    integer(threads, 1, 32)
    integer(observer_sample, 0, 4096)
    executor = ThreadPoolExecutor(max_workers=threads) if threads > 1 else nullcontext()
    with executor as pool:
        return _experiment(seed, frames, keep, suppress, pool, observer_sample)


def _experiment(seed, frames, keep, suppress, pool, observer_sample):
    start = min(frames)
    integer(keep, 1, 4096)

    observer = Stream(seed, "h2", "observer")
    observations = {}

    def arm(label, target=None, apply=False):
        live = frames[start]
        rows = []
        for t in range(start + 1, max(frames) + 1):
            if observer_sample:
                # Read the pre-update frontier without reordering it or consuming a priority.
                ranked = sorted((observer.word(t, birth), birth) for birth in live)
                observations.setdefault(label, []).append(
                    {
                        "batch": t,
                        "population": len(live),
                        "sample": [
                            {"birth_id": birth, "word": f"{raw:016x}"}
                            for raw, birth in ranked[:observer_sample]
                        ],
                    }
                )
            live, candidates = step(
                live, seed, keep, target if t == start + 1 else None, apply, pool=pool
            )
            rows.append(
                {
                    "batch": t,
                    "candidates": candidates,
                    "birth_sha256": digest(live),
                    "live": len(live),
                }
            )
        return rows

    control = arm("control")
    admitted = [c["birth_id"] for c in control[0]["candidates"] if c["accepted"]]
    target = min(admitted) if suppress is None else suppress
    require(target in admitted, "suppress an admitted first-batch birth")
    sham = arm("sham", target)
    treated = arm("suppression", target, True)
    require(control == sham, "sham divergence")
    if keep >= len(frames[max(frames)]):
        for row in control:
            require(row["birth_sha256"] == digest(frames[row["batch"]]), "native lineage mismatch")
    result = {
        "seed": seed,
        "domain": DOMAIN,
        "keep": keep,
        "start": start,
        "through": max(frames),
        "initial": frames[start],
        "target": target,
        "journal": [
            {
                "arm": arm,
                "batch": start + 1,
                "operation": "suppress_birth",
                "target": target,
                "applied": arm == "suppression",
            }
            for arm in ("sham", "suppression")
        ],
        "shared_priorities": compare(control, treated, frames[start]),
        "control": control,
        "sham": sham,
        "suppression": treated,
    }

    if observer_sample:
        require(observations["control"] == observations["sham"], "observer sham divergence")
        result["observations"] = observations
    return result


def execute(args):
    require(not args.export.exists(), "lineage export already exists")
    integer(args.batch, 0, 11)
    integer(args.through, 1, 12)
    integer(args.threads, 1, 32)
    integer(args.observer_sample, 0, 4096)
    seed, ref, frames = source(args)
    result = experiment(
        seed,
        frames,
        args.keep,
        args.suppress,
        threads=args.threads,
        observer_sample=args.observer_sample,
    )
    result["simulation_sha256"] = digest({k: v for k, v in result.items() if k != "observations"})
    result["execution"] = {
        "threads": args.threads,
        "observer_sample": args.observer_sample,
        "generator": "rng.v2",
        "observer_domain": "stream.observer",
        "observer_process": "h2",
        "address": "address.v1",
    }
    result.update(format=FORMAT, source=ref)
    result["sha256"] = digest(result)
    with args.export.open("x", encoding="utf-8") as f:
        f.write(encode(result) + "\n")
    return {
        k: v
        for k, v in result.items()
        if k not in ("initial", "control", "sham", "suppression", "observations")
    }
