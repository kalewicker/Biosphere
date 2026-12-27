"""Separate selective transport from cross-tile chemical reactions."""

from runtime.plan import require

from . import compartments as cells
from . import world
from .compartments import SIZE, STEPS, STOCK, tile
from .transport import SIDE

REFERENCE = {"S": "C0", "U": "C100"}
MINIMUM = {"E": 1, "EB": 1, "P": 4}
ARMS = ("S", "E", "B", "EB", "U", "P")


def exchange(state, seed, tick, minimum):
    after = state.copy()
    events = []
    for i, j in world.edges(SIDE, ["exchange", seed], tick):
        if tile(i) == tile(j):
            continue
        a, b = state[i], state[j]
        if bool(a["atoms"]) == bool(b["atoms"]):
            continue
        chain = a if a["atoms"] else b
        if len(chain["atoms"]) < minimum:
            continue
        e = world.event(
            [tick, "exchange", seed, i, j, chain["entity"]],
            [a, b],
            [(i, b["atoms"], a["heat"], b["entity"]), (j, a["atoms"], b["heat"], a["entity"])],
            "exchange",
        )
        events.append(e)
        for w in e["writes"]:
            c = w["after"]
            after[c["site"]] = c
    return after, events


def bond_only(event):
    a, b = event["reads"]
    i, j = a["site"], b["site"]
    if tile(i) == tile(j) or event["key"][1] not in ("hop", "cleave"):
        return event
    tick, _, seed = event["key"][:3]
    return world.event(
        [tick, "hold", seed, i, j, [a["entity"], b["entity"]]],
        [a, b],
        [(c["site"], c["atoms"], c["heat"], c["entity"]) for c in (a, b)],
        "hold",
    )


def layers(seed, arm):
    require(arm in ARMS, "unknown exchange arm")
    if arm in REFERENCE:
        for tick, layer, _ in cells.layers(seed, REFERENCE[arm]):
            yield tick, layer
        return
    events = list(world.initial({"side": SIDE, "stock": STOCK, "seed": seed}))
    state = world.apply(events, SIZE)
    atoms = world.inventory(state)
    yield 0, {"events": events, "ledger": world.audit(state, atoms)}
    opened = arm in ("B", "EB")
    for tick in range(1, STEPS + 1):
        events = list(cells.shuffle(state, seed, tick))
        state = world.apply(events, SIZE)
        world.audit(state, atoms)
        if arm in MINIMUM:
            state, moves = exchange(state, seed, tick, MINIMUM[arm])
            world.audit(state, atoms)
            events.extend(moves)
        updates = list(cells.react(state, seed, tick, opened))
        if opened:
            updates = [bond_only(e) for e in updates]
        state = world.apply(updates, SIZE)
        yield tick, {"events": events + updates, "ledger": world.audit(state, atoms)}
