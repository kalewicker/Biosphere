"""S02 interventions. No detector input or type-specific transport."""

from collections import Counter

from runtime.plan import digest, integer, require

from . import world

SIDE = 16
STEPS = 384
STOCK = 144
FACTORS = "HMDX"


def diffuse(a, b, coin):
    gap = a - b
    if abs(gap) > 1 or (abs(gap) == 1 and coin):
        delta = 1 if gap > 0 else -1
        return a - delta, b + delta
    return a, b


def transport(state, seed, tick, op, stats):
    require(op in ("heat", "move"), "unknown transport")
    after = state.copy()
    events = []
    for i, j in world.edges(SIDE, [op, seed], tick):
        a, b = state[i], state[j]
        x, y = a["heat"], b["heat"]
        if op == "heat":
            coin = abs(x - y) == 1 and int(digest(["exchange", seed, tick, i, j])[-1], 16) % 2
            h, k = diffuse(x, y, coin)
            if h == x:
                continue
            stats["heat_moved"] += 1
            left, right = a, b
        else:
            if bool(a["atoms"]) == bool(b["atoms"]):
                continue
            h, k = x, y
            left, right = b, a
            stats["extra_hops"] += 1
        event = world.event(
            [tick, op, seed, i, j],
            [a, b],
            [(i, left["atoms"], h, left["entity"]), (j, right["atoms"], k, right["entity"])],
            op,
        )
        events.append(event)
        for write in event["writes"]:
            cell = write["after"]
            after[cell["site"]] = cell
    return after, events


def reactions(state, seed, tick, protect, stats):
    for e in world.update(state, SIDE, seed, tick):
        a, b = e["reads"]
        if len(a["atoms"]) > 1 and not b["atoms"]:
            stats["hot" if a["heat"] else "cold"] += 1
        op = e["key"][1]
        if op == "cleave" and protect:
            draw = int(digest(["retain", seed, tick, a["entity"]])[-1], 16) % 4
            if draw:
                stats["vetoes"] += 1
                i, j = a["site"], b["site"]
                op = "hop"
                e = world.event(
                    [tick, op, seed, i, j, [a["entity"], None]],
                    [a, b],
                    [(i, [], a["heat"], None), (j, a["atoms"], b["heat"], a["entity"])],
                    op,
                )
                e["veto"] = True
        if op in ("bond", "cleave"):
            stats[op] += 1
        yield e


def layers(seed, arm):
    integer(seed, 0)
    require(isinstance(arm, str) and len(arm) == 4 and set(arm) <= set("01"), "invalid arm")
    heat, move, protect, shuffle = (c == "1" for c in arm)
    n = SIDE**2
    events = list(world.initial({"side": SIDE, "stock": STOCK, "seed": seed}))
    state = world.apply(events, n)
    atoms = world.inventory(state)
    require(len(atoms) == STOCK, "wrong starting inventory")
    stats = Counter()
    yield 0, {"events": events, "ledger": world.audit(state, atoms)}, stats
    for tick in range(1, STEPS + 1):
        events = []
        if shuffle:
            events = list(world.permute(state, seed, tick))
            state = world.apply(events, n)
            world.audit(state, atoms)
        for enabled, op in ((heat, "heat"), (move, "move")):
            if enabled:
                state, updates = transport(state, seed, tick, op, stats)
                events.extend(updates)
                world.audit(state, atoms)
        local = list(reactions(state, seed, tick, protect, stats))
        state = world.apply(local, n)
        events.extend(local)
        yield tick, {"events": events, "ledger": world.audit(state, atoms)}, stats
