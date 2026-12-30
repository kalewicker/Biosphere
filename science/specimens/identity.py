"""MET10. Competing spatial and process identities on native E10 Life records."""

from functools import lru_cache
from itertools import product

from runtime.plan import encode, require

from . import detectors as d
from .study import mask, paste
from .worlds import L, N, digest, life

CUT = L["capture"] + 1
POLICY = {
    "version": "identity.v1",
    "side": N,
    "capture": CUT,
    "stop": L["stop"],
    "radius": 2,
    "weights": {"displacement": 1, "overlap_loss": 1, "structural_change": 2},
    "motif_window": 8,
    "partition": "rotate minimum site among capture groups",
}

RADIUS = POLICY["radius"]
OFFSETS = tuple(product(range(-RADIUS, RADIUS + 1), repeat=2))


@lru_cache(maxsize=4096)
def cost(before, after):
    """Integer costs on the torus. Structural difference is measured after alignment."""
    weights = POLICY["weights"]
    options = []
    for dx, dy in OFFSETS:
        aligned = d.shift(before, dx, dy, N, N)
        if aligned & after:
            distance = abs(dx) + abs(dy)
            change = len(aligned ^ after)
            score = weights["displacement"] * distance + weights["structural_change"] * change
            options.append((score, distance, dx, dy, change))
    if not options:
        return None
    value, distance, dx, dy, change = min(options)
    loss = len(before ^ after)
    return {
        "total": value + weights["overlap_loss"] * loss,
        "delta": [dx, dy],
        "displacement": distance,
        "overlap_loss": loss,
        "structural_change": change,
        "shared": len(before & after),
    }


def associate(previous, current):
    """Keep all overlaps and every reciprocal nearest alternative, including ties."""
    candidates = []
    best = {}
    for a, b in product(previous, current):
        if a["kind"].split("/")[0] != b["kind"].split("/")[0]:
            continue
        terms = cost(frozenset(a["sites"]), frozenset(b["sites"]))
        if terms is None:
            continue
        candidates.append((a, b, terms))
        for node in (a, b):
            key = node["id"]
            best[key] = min(best.get(key, terms["total"]), terms["total"])
    for a, b, terms in candidates:
        nearest = best[a["id"]] == terms["total"] == best[b["id"]]
        if terms["shared"] or nearest:
            link = {"cost": terms, "reciprocal_best": nearest}
            a["children"].append(dict(link, id=b["id"]))
            b["parents"].append(dict(link, id=a["id"]))


def neighborhoods(sites):
    # A process candidate may span a one-cell gap in a disconnected phase.
    remaining = set(sites)
    while remaining:
        group = {min(remaining)}
        while True:
            expanded = d.margin(d.margin(group, N, N), N, N) & remaining
            if expanded == group:
                break
            group = expanded
        remaining -= group
        yield frozenset(group)


def motifs(windows):
    """Recognize at least two complete translated cycles ending now, using only past observations."""
    if len(windows) < POLICY["motif_window"]:
        return
    for sites in windows[-1]:
        for period in range(1, L["max_period"] + 1):
            found = False
            for dx, dy in OFFSETS:
                prior = d.shift(sites, -dx, -dy, N, N)
                if prior not in windows[-1 - period]:
                    continue
                # Work backward through overlapping candidates. Require a single connected
                # history in time and the same translation at each phase.
                paths = [(sites,)]
                for j in range(1, POLICY["motif_window"]):
                    paths = [
                        (*path, part)
                        for path in paths
                        for part in windows[-1 - j]
                        if part & path[-1]
                        and (j < period or d.shift(part, dx, dy, N, N) == path[j - period])
                    ]
                    if not paths:
                        break
                if paths:
                    yield f"motif/{period}/{dx}/{dy}", sorted(sites)
                    found = True
                    break
            if found:
                break


def history(key, observations):
    frames = []
    previous = []
    for t, parts in enumerate(observations):
        nodes = [
            {"id": f"{key}/{t}/{i}", "sites": sites, "kind": kind, "parents": [], "children": []}
            for i, (kind, sites) in enumerate(sorted(parts))
        ]
        associate(previous, nodes)
        frames.append(nodes)
        previous = nodes
    for t, nodes in enumerate(frames):
        for node in nodes:
            node["incoming"] = d.relation(node["parents"], "merge") if t else "start"
            node["outgoing"] = (
                d.relation(node["children"], "split") if t < len(frames) - 1 else "end"
            )
    return frames


def partition(nodes):
    groups = [set(node["sites"]) for node in nodes]
    require(
        len(groups) > 1 and sum(map(len, groups)) == len(set.union(*groups)), "need disjoint groups"
    )
    chosen = [min(g) for g in groups]
    return [(g - {chosen[i]}) | {chosen[i - 1]} for i, g in enumerate(groups)]


def incarnations(masks):
    """Continuous site occupancy, with frame zero marking left-censored births."""
    births = {}
    for t, sites in enumerate(masks):
        births = {i: births.get(i, t) for i in sites}
        yield births


def compare(frames, births, bin_dir):
    """Select at capture. Score both isolated continuations against all linked descendants."""
    nodes = frames[CUT]
    result = []
    horizon = L["stop"] - CUT
    for node, control in zip(nodes, partition(nodes), strict=True):
        sites = set(node["sites"])
        runs = [life(paste(group), horizon, bin_dir) for group in (sites, control)]
        original = {(i, births[CUT][i]) for i in sites}
        rows = []
        current = [node]
        for dt in range(1, horizon + 1):
            ids = {link["id"] for n in current for link in n["children"]}
            current = [n for n in frames[CUT + dt] if n["id"] in ids]
            observed = {i for n in current for i in n["sites"]}
            survivors = {i for i in observed if (i, births[CUT + dt][i]) in original}
            rows.append(
                {
                    "time": CUT + dt,
                    "descendants": sorted(ids),
                    "surviving_sites": sorted(survivors),
                    "exact": [bool(observed) and mask(run[dt]) == observed for run in runs],
                }
            )
        result.append(
            {
                "id": node["id"],
                "sites": sorted(sites),
                "control": sorted(control),
                "complete_replacement": next(
                    (
                        row["time"]
                        for row in rows
                        if row["descendants"] and not row["surviving_sites"]
                    ),
                    None,
                ),
                "held_out": rows,
                "exact": [sum(row["exact"][i] for row in rows) for i in (0, 1)],
            }
        )
    return result


def seed(kind, offsets):
    return paste({((y + b) % N) * N + (x + a) % N for a, b in offsets for x, y in L[kind]})


def evaluate(bin_dir=None):
    phases = {
        kind: list(map(mask, life(seed(kind, [(0, 0)]), steps, None)))
        for kind, steps in (("glider", 3), ("beacon", 1))
    }
    bank = d.templates(phases, N, N)
    result = {}
    for scene, kind, offsets in (
        ("twins", "glider", L["offsets"]["twins"]),
        ("beacons", "beacon", [(14, 14), (6, 6)]),
    ):
        raw = life(seed(kind, offsets), L["stop"], bin_dir)
        masks = list(map(mask, raw))
        births = list(incarnations(masks))
        neighborhoods_by_tick = [list(neighborhoods(s)) for s in masks]
        observations = {
            "component": [list(d.components(s, N, N)) for s in masks],
            "template": [list(d.matches(s, bank)) for s in masks],
            "process": [
                list(motifs(neighborhoods_by_tick[max(0, t + 1 - POLICY["motif_window"]) : t + 1]))
                for t in range(len(raw))
            ],
        }
        claims = {}
        for detector, parts in observations.items():
            frames = history(scene + "/" + detector, parts)
            claims[detector] = {"frames": frames, "comparisons": compare(frames, births, bin_dir)}
        result[scene] = {
            "frames_sha256": [digest(r) for r in raw],
            "occupancy": [[list(pair) for pair in sorted(frame.items())] for frame in births],
            "claims": claims,
        }
    return {"policy": POLICY, "scenes": result}


def verify(report):
    require(encode(report) == encode(evaluate()), "identity replay mismatch")
