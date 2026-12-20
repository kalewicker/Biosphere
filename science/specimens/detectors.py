"""Pure spatial detectors. All sites are row-major indices on a periodic grid."""

from itertools import product


def shift(sites, dx, dy, w, h):
    return frozenset(((i // w + dy) % h) * w + (i % w + dx) % w for i in sites)


def margin(sites, w, h):
    return set().union(*(shift(sites, x, y, w, h) for x, y in product((-1, 0, 1), repeat=2)))


def components(sites, w, h):
    remaining = set(sites)
    while remaining:
        front = {min(remaining)}
        group = set()
        while front:
            group.update(front)
            remaining.difference_update(front)
            front = margin(front, w, h) & remaining
        yield "component", sorted(group)


def templates(phases, w, h):
    """Index translated patterns by one member to avoid scanning all translations per frame."""
    bank = {}
    for kind, cycle in phases.items():
        for phase, pattern in enumerate(cycle):
            for y, x in product(range(h), range(w)):
                moved = shift(pattern, x, y, w, h)
                bank.setdefault(min(moved), []).append((kind, phase, moved, margin(moved, w, h)))
    return bank


def matches(sites, bank):
    for anchor in sorted(sites):
        for kind, phase, moved, window in bank.get(anchor, ()):
            if sites & window == moved:
                yield f"{kind}/{phase}", sorted(moved)


def track(name, frames, detect):
    """Each observation is a node. Leave splits, merges and unmatched endpoints explicit."""
    history = []
    previous = []
    for t, sites in enumerate(frames):
        nodes = []
        for kind, indices in detect(sites):
            mask = set(indices)
            node = {
                "id": f"{name}/{t}/{len(nodes)}",
                "kind": kind,
                "sites": indices,
                "parents": [],
                "children": [],
                "confidence": 1,
            }
            for old in previous:
                if old["kind"].split("/")[0] != kind.split("/")[0]:
                    continue
                shared = len(mask.intersection(old["sites"]))
                if shared:
                    strength = shared / len(mask.union(old["sites"]))
                    old["children"].append({"id": node["id"], "iou": strength})
                    node["parents"].append({"id": old["id"], "iou": strength})
            nodes.append(node)
        history.append({"time": t, "nodes": nodes, "gap": not nodes})
        previous = nodes
    for frame in history:
        for node in frame["nodes"]:
            node["incoming"] = "start" if frame["time"] == 0 else relation(node["parents"], "merge")
            node["outgoing"] = (
                "end" if frame is history[-1] else relation(node["children"], "split")
            )
    return history


def relation(links, multiple):
    if not links:
        return "gap"
    return multiple if len(links) > 1 else "unique"


def cycle(prefix, n, max_period):
    """Fit only to a supplied prefix. Require two complete nonempty cycles."""
    displacements = sorted(
        product(range(-n // 2, n // 2), repeat=2), key=lambda d: (d[0] ** 2 + d[1] ** 2, d)
    )
    for period in range(1, min(max_period, len(prefix) // 2) + 1):
        for dx, dy in displacements:
            if all(
                shift(s, dx, dy, n, n) == prefix[t + period] for t, s in enumerate(prefix[:-period])
            ):
                return period, dx, dy
    return None


def forecast(history, stop, n, max_period):
    prefix = [frozenset(i for node in f["nodes"] for i in node["sites"]) for f in history]
    if not prefix or not all(prefix):
        return {"reason": "missing detection", "masks": []}
    fit = cycle(prefix, n, max_period) if max_period else (1, 0, 0)
    if not fit:
        return {"reason": "no translated recurrence", "masks": []}
    period, dx, dy = fit
    masks = []
    for t in range(len(prefix), stop + 1):
        prefix.append(shift(prefix[t - period], dx, dy, n, n))
        masks.append(sorted(prefix[-1]))
    return {"period": period, "delta": [dx, dy], "masks": masks}


def score(prediction, observed):
    if not prediction["masks"]:
        return {
            "available": 0,
            "missing": len(observed),
            "exact": None,
            "mean_iou": None,
            "frames": [],
        }
    rows = []
    for guess, actual in zip(prediction["masks"], observed, strict=True):
        mask = set(guess)
        rows.append({"exact": mask == actual, "iou": len(mask & actual) / len(mask | actual)})
    return {
        "available": len(rows),
        "missing": 0,
        "exact": sum(r["exact"] for r in rows),
        "mean_iou": sum(r["iou"] for r in rows) / len(rows),
        "frames": rows,
    }
