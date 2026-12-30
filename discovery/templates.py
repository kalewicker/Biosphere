"""Editable, bounded research designs sharing the E07 CPU worker and scoring rules."""

from runtime.plan import integer, require

from .archive import digest
from .model import CFG, FORK, SIDE, STOP, draw, selections


def plan(design):
    fields = {
        "master_seed",
        "rules",
        "initial_live",
        "discovery_seeds",
        "validation_seeds",
        "per_policy",
        "intervention",
    }
    require(isinstance(design, dict) and set(design) == fields, "invalid research design fields")
    master = integer(design["master_seed"], 0)
    size = integer(design["rules"], 2, 64)
    live = integer(design["initial_live"], 1, SIDE**2 - 1)
    quota = integer(design["per_policy"], 0, 8)
    train, test = design["discovery_seeds"], design["validation_seeds"]
    require(isinstance(train, list) and train and isinstance(test, list), "expected seed lists")
    require(len(train) + len(test) <= CFG["max_trials"], "too many seeds")
    seeds = [integer(s, 0) for s in train + test]
    require(len(set(seeds)) == len(seeds), "duplicate or overlapping seeds")
    require(bool(test) == bool(quota), "validation seeds and promotion quota must agree")
    require(
        design["intervention"] in (("flip", "shuffle") if test else ("none",)),
        "invalid intervention",
    )
    promoted = 2 * quota + int(bool(test))
    require(promoted <= size, "reserve one low-score rule after promotion")
    discovery = size * len(train)
    parents = promoted * len(test)
    trials = discovery + 3 * parents
    updates = discovery * CFG["short_stop"] + parents * (STOP + 2 * (STOP - FORK))
    require(
        trials <= CFG["max_trials"] and updates <= CFG["max_updates"], "research budget exceeded"
    )
    starts = {}
    for seed in seeds:
        cells = bytearray(SIDE**2)
        for pick in draw(f"initial/{seed}", range(len(cells)), live, master):
            cells[pick["item"]] = 1
        starts[str(seed)] = cells.hex()
    require(len(set(starts.values())) == len(seeds), "duplicate initial grids")
    settings = dict(CFG, **design, protocol="research-v1", max_trials=trials, max_updates=updates)
    settings.pop("interrupt_after_random")
    return {
        "settings": settings,
        "design_sha256": digest(settings),
        "starts": starts,
        "proposals": list(draw("rules", range(130560), size, master)),
        "budget": {
            "discovery": discovery,
            "parents": parents,
            "descendants": 2 * parents,
            "trials": trials,
            "updates": updates,
            "cell_updates": updates * SIDE**2,
        },
    }


def promote(scores, design):
    if not design["per_policy"]:
        return
    picks = list(selections(scores, design["per_policy"], design["master_seed"]))
    yield from picks
    selected = {p["rule"] for p in picks}
    low = min((r for r in scores if r not in selected), key=scores.get)
    yield {"rule": low, "policy": "low_score", "score": scores[low]}


def shuffle(initial, seed, master):
    # Share the permutation across rules within a validation seed block.
    order = [p["item"] for p in draw(f"shuffle/{seed}", range(len(initial)), len(initial), master)]
    result = bytes(initial[i] for i in order)
    return result, {
        "kind": "shuffle",
        "permutation_sha256": digest(order),
        "live": sum(initial),
        "unchanged": result == initial,
    }
