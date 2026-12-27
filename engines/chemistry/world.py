"""Closed lattice gas of oriented chains with reversible end bonding."""

from collections import Counter
from itertools import pairwise

from runtime.plan import digest, integer, require

SPECIES = "ABC"


def parameters(seed, side, stock, steps, shuffled):
    integer(seed, 0)
    integer(side, 2, 12)
    require(side % 2 == 0, "side must be even")
    integer(stock, 0, side * side)
    integer(steps, 1, 96)
    require(type(shuffled) is bool, "invalid shuffle flag")
    return {"seed": seed, "side": side, "stock": stock, "steps": steps, "shuffled": shuffled}


def order(n, seed, tick, domain):
    return sorted(range(n), key=lambda i: digest([domain, seed, tick, i]))


def edges(side, seed, tick):
    """One oriented horizontal or vertical perfect matching, including seams."""
    draw = int(digest(["matching", seed, tick])[:2], 16)
    vertical, phase, reverse = draw & 1, (draw >> 1) & 1, draw & 4
    for line in range(side):
        for offset in range(phase, side, 2):
            a, b = offset, (offset + 1) % side
            if reverse:
                a, b = b, a
            if vertical:
                yield a * side + line, b * side + line
            else:
                yield line * side + a, line * side + b


def reaction(left, right, heat, draw):
    """Return ordered atom lists, local heat and the transition label."""
    if left and right:
        if left[-1][0] != right[0][0]:
            return left + right, [], heat + 1, "bond"
        return left, right, heat, "blocked"
    if left and len(left) > 1 and heat and draw % 2 == 0:
        cut = 1 + (draw // 2) % (len(left) - 1)
        return left[:cut], left[cut:], heat - 1, "cleave"
    return right, left, heat, "hop" if left or right else "idle"


def event(key, reads, outputs, op):
    eid = digest(key)
    writes = []
    births = []
    deaths = []
    if op in ("bond", "cleave"):
        deaths = [r["entity"] for r in reads if r["entity"]]
    for slot, (site, atoms, heat, entity) in enumerate(outputs):
        if atoms and op in ("init", "bond", "cleave"):
            entity = digest(["chain", eid, slot])
            births.append(entity)
        writes.append(
            {
                "after": {
                    "site": site,
                    "atoms": atoms,
                    "heat": heat,
                    "entity": entity if atoms else None,
                    "producer": eid,
                }
            }
        )
    return {
        "id": eid,
        "key": key,
        "reads": reads,
        "writes": writes,
        "births": births,
        "deaths": deaths,
        "rivals": [],
    }


def initial(p):
    n = p["side"] ** 2
    seed = p["seed"]
    occupied = set(order(n, seed, 0, "stock")[: p["stock"]])
    for i in range(n):
        key = [0, "init", seed, i]
        kind = SPECIES[int(digest(["species", seed, i])[:16], 16) % len(SPECIES)]
        atoms = [kind + digest(["atom", digest(key)])] if i in occupied else []
        yield event(key, [], [(i, atoms, 0, None)], "init")


def permute(state, seed, tick):
    # Simultaneous snapshot reads. Heat belongs to the destination site.
    for i, j in enumerate(order(len(state), seed, tick, "shuffle")):
        src, dst = state[j], state[i]
        yield event(
            [tick, "shuffle", seed, i, j],
            [src, dst],
            [(i, src["atoms"], dst["heat"], src["entity"])],
            "shuffle",
        )


def update(state, side, seed, tick):
    for i, j in edges(side, seed, tick):
        a, b = state[i], state[j]
        pair = [a["entity"], b["entity"]]
        draw = int(digest(["cut", seed, tick, pair])[:16], 16)
        x, y, h, op = reaction(a["atoms"], b["atoms"], a["heat"], draw)
        u, v = a["entity"], b["entity"]
        if op == "hop":
            u, v = v, u
        yield event([tick, op, seed, i, j, pair], [a, b], [(i, x, h, u), (j, y, b["heat"], v)], op)


def apply(events, n):
    state = {w["after"]["site"]: w["after"] for e in events for w in e["writes"]}
    require(
        len(state) == n == sum(len(e["writes"]) for e in events) and set(state) == set(range(n)),
        "incomplete or overlapping lattice writes",
    )
    return state


def inventory(state):
    return sorted(atom for s in state.values() for atom in s["atoms"])


def audit(state, atoms):
    require(inventory(state) == atoms and len(set(atoms)) == len(atoms), "atom inventory changed")
    entities = set()
    heat = bonds = 0
    for cell in state.values():
        chain = cell["atoms"]
        require(bool(chain) == bool(cell["entity"]) and cell["heat"] >= 0, "invalid lattice cell")
        heat += cell["heat"]
        if chain:
            require(all(a[0] != b[0] for a, b in pairwise(chain)), "incompatible bond")
            entities.add(cell["entity"])
            bonds += len(chain) - 1
    require(len(entities) + bonds == len(atoms), "duplicate molecule identity")
    require(heat + len(entities) == len(atoms), "energy imbalance")
    return {
        "atoms": len(atoms),
        "species": dict(Counter(a[0] for a in atoms)),
        "chains": len(entities),
        "bonds": bonds,
        "heat": heat,
        "energy": heat + len(entities),
    }


def layers(p):
    yield from _evolve(parameters(**p))


def scaling_layers(seed, side, shuffled):
    """S01 extends the census horizon without changing the archive limits."""
    integer(seed, 0)
    require(type(side) is int and side in (4, 8, 16) and type(shuffled) is bool, "invalid S01 arm")
    yield from _evolve(
        {"seed": seed, "side": side, "stock": 9 * side**2 // 16, "steps": 384, "shuffled": shuffled}
    )


def _evolve(p):
    n = p["side"] ** 2
    events = list(initial(p))
    state = apply(events, n)
    atoms = inventory(state)
    require(len(atoms) == p["stock"], "initial stock mismatch")
    yield 0, {"events": events, "ledger": audit(state, atoms)}
    for tick in range(1, p["steps"] + 1):
        shuffle = []
        if p["shuffled"]:
            shuffle = list(permute(state, p["seed"], tick))
            state = apply(shuffle, n)
            audit(state, atoms)
        events = list(update(state, p["side"], p["seed"], tick))
        state = apply(events, n)
        yield tick, {"events": shuffle + events, "ledger": audit(state, atoms)}
