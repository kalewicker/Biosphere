"""Track structural types, freezing constructive levels at first persistence."""

from collections import Counter, defaultdict

from .histograms import require


def level_of(levels):
    """Distinct structural types enter once, regardless of copy number."""
    m = max(levels.values(), default=0)
    return m + int(sum(x == m for x in levels.values()) >= 2)


def measure(frames, survival):
    """Each observation lists links and necessary parts from the previous frame."""
    require(type(survival) is int and survival >= 0, "invalid persistence interval")
    tracks = {}
    previous = {}
    observed = set()
    confirmed = {}
    series = []
    by_type = defaultdict(list)
    gaps = defaultdict(list)
    last_seen = {}
    for tick, nodes in frames:
        first = not series
        require(first or tick == series[-1]["tick"] + 1, "missing observation frame")
        index = {n["id"]: n for n in nodes}
        require(len(index) == len(nodes), "duplicate observation")
        children = Counter(p for node in nodes for p in node["links"])
        active = set()
        for node in nodes:
            links = node["links"]
            require(
                set(node["parts"]) <= set(links) <= previous.keys()
                and len(set(links)) == len(links),
                "invalid observation link",
            )
            kind = node["type"]
            old = previous[links[0]] if len(links) == 1 else None
            if (
                old
                and children[old["id"]] == 1
                and old["type"] == kind
                and node.get("continuous", True)
            ):
                key = old["track"]
            else:
                key = node["id"]
                require(key not in tracks, "reused track")
                parts = {previous[p]["type"] for p in node["parts"]}
                eligible = {p: confirmed[p]["level"] for p in sorted(parts) if p in confirmed}
                track = {
                    "id": key,
                    "type": kind,
                    "formed": tick,
                    "left_censored": first,
                    "parents": sorted({previous[p]["track"] for p in links}),
                    "persistent_parts": eligible,
                    "merge": len(links) > 1,
                    "split": any(children[p] > 1 for p in links),
                }
                tracks[key] = track
                by_type[kind].append(track)
            node["track"] = key
            tracks[key]["last"] = tick
            active.add(key)
        present = {n["type"] for n in nodes}
        if first:
            baseline = set(present)
        new = present - observed
        returned = (present & observed) - {n["type"] for n in previous.values()}
        for kind in returned:
            gaps[kind].append([last_seen[kind] + 1, tick - 1])
        for kind in present:
            last_seen[kind] = tick
        observed.update(present)
        # Freeze after the whole census. A simultaneous confirmation cannot
        # contribute retroactively to another type's earlier formation.
        candidates = defaultdict(list)
        for key in sorted(active):
            track = tracks[key]
            if tick - track["formed"] == survival and track["type"] not in confirmed:
                candidates[track["type"]].append(track)
        for kind, choices in candidates.items():
            levels = [level_of(tr["persistent_parts"]) for tr in choices]
            # Conservative lower bound across tied first instances.
            confirmed[kind] = {
                "tick": tick,
                "level": min(levels),
                "candidate_levels": sorted(set(levels)),
                "tracks": [tr["id"] for tr in choices],
                "novel": kind not in baseline,
            }
        series.append(
            {
                "tick": tick,
                "instances": len(nodes),
                "richness": len(present),
                "new": sorted(new - baseline),
                "returned": sorted(returned),
                "pending": sorted(present - confirmed.keys()),
                "pending_novel": sorted(present - confirmed.keys() - baseline),
                "retained_novel": sorted(candidates.keys() - baseline),
                "persistent_types": len(confirmed),
            }
        )
        previous = index
    require(bool(series), "empty observation history")
    end = series[-1]["tick"]
    duration = end - series[0]["tick"]
    counts = Counter(tr["level"] for tr in confirmed.values())
    types = {}
    for kind, instances in sorted(by_type.items()):
        for tr in instances:
            tr["right_censored"] = tr["last"] == end
            tr["lifetime_intervals"] = tr["last"] - tr["formed"] + int(not tr["right_censored"])
        formed = sum(not tr["left_censored"] for tr in instances)
        lost = sum(not tr["right_censored"] for tr in instances)
        types[kind] = {
            "confirmation": confirmed.get(kind),
            "first_seen": instances[0]["formed"],
            "absence_intervals": gaps[kind],
            "formations": formed,
            "destructions": lost,
            "formation_rate": formed / duration if duration else None,
            "destruction_rate": lost / duration if duration else None,
        }
    return {
        "types": types,
        "tracks": list(tracks.values()),
        "timeline": series,
        "persistent_novelty": sum(v["novel"] for v in confirmed.values()),
        "reuse_depth": {
            "status": "valid" if counts else "no_persistent_types",
            "maximum": max(counts, default=None),
            "types_per_level": {str(k): v for k, v in sorted(counts.items())},
        },
    }
