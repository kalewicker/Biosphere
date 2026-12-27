"""S03 imposed spatial boundaries. Keep S02 control histories byte-identical."""

from collections import Counter

from runtime.plan import digest, require

from . import transport, world
from .transport import SIDE, STEPS, STOCK

CONTROLS = {"L": "0000", "G": "0001", "DL": "0010", "DG": "0011"}
GATES = {"C0": 0, "C25": 1, "C100": 4}
SIZE = SIDE**2
WIDTH = 4


def tile(i):
    y, x = divmod(i, SIDE)
    return y // WIDTH * (SIDE // WIDTH) + x // WIDTH


TILES = tuple(tuple(i for i in range(SIZE) if tile(i) == t) for t in range(SIZE // WIDTH**2))


def shuffle(state, seed, tick):
    # Restrict one random ordering to each tile.
    buckets = [[] for _ in TILES]
    for i in world.order(SIZE, seed, tick, "tile"):
        buckets[tile(i)].append(i)
    for sites, sources in zip(TILES, buckets, strict=True):
        for i, j in zip(sites, sources, strict=True):
            src, dst = state[j], state[i]
            yield world.event(
                [tick, "shuffle", seed, i, j],
                [src, dst],
                [(i, src["atoms"], dst["heat"], src["entity"])],
                "shuffle",
            )


def matching(seed, tick, opened):
    for i, j in world.edges(SIDE, seed, tick):
        if not opened and tile(i) != tile(j):
            # Keep the first endpoint and project the second into its tile.
            j = TILES[tile(i)][(j // SIDE % WIDTH) * WIDTH + j % WIDTH]
        yield i, j


def react(state, seed, tick, opened):
    # Same keyed cuts and D veto as S02, evaluated on the rewired matching.
    for i, j in matching(seed, tick, opened):
        a, b = state[i], state[j]
        pair = [a["entity"], b["entity"]]
        draw = int(digest(["cut", seed, tick, pair])[:16], 16)
        x, y, h, op = world.reaction(a["atoms"], b["atoms"], a["heat"], draw)
        veto = op == "cleave" and int(digest(["retain", seed, tick, pair[0]])[-1], 16) % 4 != 0
        if veto:
            x, y, h, op = [], a["atoms"], a["heat"], "hop"
        u, v = pair[::-1] if op == "hop" else pair
        e = world.event(
            [tick, op, seed, i, j, pair], [a, b], [(i, x, h, u), (j, y, b["heat"], v)], op
        )
        if veto:
            e["veto"] = True
        yield e


def inventories(state):
    return [world.inventory({i: state[i] for i in sites}) for sites in TILES]


def layers(seed, arm):
    if arm in CONTROLS:
        yield from transport.layers(seed, CONTROLS[arm])
        return
    require(arm in GATES, "unknown compartment")
    events = list(world.initial({"side": SIDE, "stock": STOCK, "seed": seed}))
    state = world.apply(events, SIZE)
    atoms = world.inventory(state)
    local = inventories(state)
    flux = Counter()
    yield 0, {"events": events, "ledger": world.audit(state, atoms)}, flux
    for tick in range(1, STEPS + 1):
        opened = int(digest(["gate", seed, tick])[-1], 16) % 4 < GATES[arm]
        flux["open_ticks"] += opened
        events = list(shuffle(state, seed, tick))
        state = world.apply(events, SIZE)
        world.audit(state, atoms)
        updates = list(react(state, seed, tick, opened))
        state = world.apply(updates, SIZE)
        if arm == "C0":
            for sites, stock in zip(TILES, local, strict=True):
                world.audit({i: state[i] for i in sites}, stock)
        yield tick, {"events": events + updates, "ledger": world.audit(state, atoms)}, flux
