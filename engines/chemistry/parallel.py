"""S05 paired S04-E chambers with scheduled whole-molecule transport."""

from runtime.plan import digest, require

from . import compartments as cells
from . import world
from .exchange import exchange
from .transport import SIDE, STOCK

SIZE = SIDE**2
CAPACITY = {"L": STOCK, "H": 224}
RELEASE = 96
END = 192
PORTS = 16
ARMS = tuple(c + s for c in CAPACITY for s in "ICD")


def connected(schedule, tick):
    return tick > 0 and (schedule == "C" or (schedule == "D" and tick > RELEASE))


def bridge(states, seed, tick):
    """Read and write chambers in order, with sites local to each chamber."""
    events = []
    for i in world.order(SIZE, seed, tick, "bridge")[:PORTS]:
        a, b = states[0][i], states[1][i]
        if bool(a["atoms"]) == bool(b["atoms"]):
            continue
        e = world.event(
            [tick, "bridge", seed, i, a["entity"], b["entity"]],
            [a, b],
            [(i, b["atoms"], a["heat"], b["entity"]), (i, a["atoms"], b["heat"], a["entity"])],
            "bridge",
        )
        for chamber, w in enumerate(e["writes"]):
            states[chamber][i] = w["after"]
        events.append(e)
    return events


def audit(states, inventory):
    # Intact chains carry unequal atom counts, while heat is site-bound.
    # Only the combined energy balance is invariant after the bridge opens.
    combined = {(c, i): cell for c, state in enumerate(states) for i, cell in state.items()}
    return world.audit(combined, inventory)


def stock_signature(events, seed):
    # Project either capacity onto exactly the sites selected at low stock.
    sites = world.order(SIZE, seed, 0, "stock")[:STOCK]
    subset = [events[i]["writes"][0]["after"] for i in sites]
    require(all(c["entity"] and len(c["atoms"]) == 1 for c in subset), "missing nested site")
    return digest(subset)


def layers(seed, arm):
    require(arm in ARMS, "unknown parallel arm")
    seeds = (seed, seed + 10000)
    capacity, schedule = arm
    events = [
        list(world.initial({"side": SIDE, "stock": CAPACITY[capacity], "seed": s})) for s in seeds
    ]
    states = [world.apply(e, SIZE) for e in events]
    inventories = [world.inventory(state) for state in states]
    require(all(len(a) == CAPACITY[capacity] for a in inventories), "wrong capacity")
    inventory = sorted(inventories[0] + inventories[1])
    nested = [stock_signature(e, s) for e, s in zip(events, seeds, strict=True)]
    yield (
        0,
        {"chambers": events, "bridge": [], "ledger": audit(states, inventory), "nested": nested},
    )
    for tick in range(1, END + 1):
        events = []
        for c, s in enumerate(seeds):
            shuffled = list(cells.shuffle(states[c], s, tick))
            states[c] = world.apply(shuffled, SIZE)
            states[c], moves = exchange(states[c], s, tick, 1)
            events.append(shuffled + moves)
        audit(states, inventory)
        transfers = bridge(states, seed, tick) if connected(schedule, tick) else []
        if transfers:
            audit(states, inventory)
        for c, s in enumerate(seeds):
            reactions = list(cells.react(states[c], s, tick, False))
            states[c] = world.apply(reactions, SIZE)
            events[c].extend(reactions)
            if not connected(schedule, tick):
                world.audit(states[c], inventories[c])
        yield tick, {"chambers": events, "bridge": transfers, "ledger": audit(states, inventory)}
