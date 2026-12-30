"""Bounded particle specimens, deterministic field exchange and insertion replay."""

from copy import deepcopy

from engines.coupled import genomes

from .museum import SCHEMA
from .plan import digest, integer, require

WIDTH, HEIGHT = 24, 12
ROLES = {"P": "Particle", "S": "Water sensor", "A": "Release actuator"}
SIGNS = ["negative", "zero", "positive"]


def connected(keys, edges):
    adjacent = {k: set() for k in keys}
    for a, b in edges:
        adjacent[a].add(b)
        adjacent[b].add(a)
    unseen = set(keys)
    groups = []
    while unseen:
        todo = [min(unseen)]
        group = []
        while todo:
            key = todo.pop()
            if key in unseen:
                unseen.remove(key)
                group.append(key)
                todo.extend(adjacent[key])
        groups.append(sorted(group))
    return groups


def develop(genome):
    decoded = genomes.decode(genome)["phenotype"]
    require(
        genome["kind"] == "graph" and 2 <= len(decoded["nodes"]) <= 32, "Draw 2 to 32 particles"
    )
    roles = decoded["nodes"]
    require(
        set(roles) <= ROLES.keys() and roles.count("S") == roles.count("A") == 1,
        "Bind one water sensor and one release actuator",
    )
    points = {}
    bonds = []
    for i, j, tag in decoded["edges"]:
        if i == j:
            parts = tag.split(".")
            require(
                len(parts) == 3 and parts[0] == "site" and i not in points, "Invalid particle site"
            )
            points[i] = [integer(int(k), 0, 10) for k in parts[1:]]
        else:
            require(i < j and tag in SIGNS, "Invalid bond")
            bonds.append([i, j, SIGNS.index(tag) - 1])
    require(
        len(points) == len(roles) == len(set(map(tuple, points.values()))),
        "Missing or overlapping particle",
    )
    pairs = [(i, j) for i, j, _ in bonds]
    require(
        len(set(pairs)) == len(pairs) and len(connected(points, pairs)) == 1,
        "Connect all particles",
    )
    return {"points": [points[i] for i in range(len(roles))], "roles": roles, "bonds": bonds}


def specimen(points, roles, bonds, stores):
    edges = [[i, i, f"site.{x}.{y}"] for i, (x, y) in enumerate(points)]
    edges.extend([i, j, SIGNS[integer(weight, -1, 1) + 1]] for i, j, weight in bonds)
    genome = {"kind": "graph", "data": "".join(roles), "edges": sorted(edges)}
    body = develop(genome)
    require(len(stores) == len(body["points"]), "Missing somatic state")
    return {
        "schema": SCHEMA,
        "kind": "organism",
        "selector": "fixed-particles-v1",
        "origin": {
            "source": "Studio organism editor",
            "interval": [0, 0],
            "license": "Local specimen",
        },
        "genome": genome,
        "stores": [integer(x, 0, 16) for x in stores],
    }


def restore(data):
    body = develop(data["genome"])
    require(
        digest(specimen(**body, stores=data["stores"])) == digest(data),
        "Specimen reconstruction mismatch",
    )
    return body


def blank():
    return {"tick": 0, "field": [8] * (WIDTH * HEIGHT), "particles": {}, "bonds": [], "events": []}


def insert(world, data, dx=0, dy=0):
    body = restore(data)
    integer(dx, 0, WIDTH - 1)
    integer(dy, 0, HEIGHT - 1)
    require(
        len(world["events"]) < 128 and len(world["particles"]) + len(body["points"]) <= 128,
        "World capacity reached",
    )
    require(len(world["field"]) == WIDTH * HEIGHT, "Missing water field")
    occupied = {tuple(p["site"]) for p in world["particles"].values()}
    event = digest(["insert.v1", world["tick"], len(world["events"]), digest(data), dx, dy])
    mapping = {}
    out = deepcopy(world)
    for i, (x, y) in enumerate(body["points"]):
        site = (x + dx, y + dy)
        require(
            site[0] < WIDTH and site[1] < HEIGHT and site not in occupied,
            "Particle collision or outside target",
        )
        key = digest(["particle.v1", event, i])
        mapping[str(i)] = key
        out["particles"][key] = {
            "site": list(site),
            "role": body["roles"][i],
            "store": data["stores"][i],
            "activity": 0,
            "local": i,
        }
    for i, j, w in body["bonds"]:
        out["bonds"].append([mapping[str(i)], mapping[str(j)], w])
    out["events"].append(
        {
            "event": event,
            "tick": world["tick"],
            "offset": [dx, dy],
            "mapping": mapping,
            "specimen": deepcopy(data),
            "input": sum(data["stores"]),
        }
    )
    return out


def inventory(world):
    return sum(world["field"]) + sum(p["store"] for p in world["particles"].values())


def advance(world):
    require(world["tick"] < 1024, "World tick limit reached")
    new = deepcopy(world)
    new["tick"] += 1
    parts = world["particles"]
    updated = new["particles"]
    drive = dict.fromkeys(parts, 0)
    remaining = {k: p["store"] for k, p in parts.items()}
    flux = []
    for a, b, weight in world["bonds"]:
        drive[a] += weight * parts[b]["activity"]
        drive[b] += weight * parts[a]["activity"]
        if parts[a]["store"] < parts[b]["store"]:
            a, b = b, a
        if remaining[a] and parts[a]["store"] - parts[b]["store"] >= 2:
            remaining[a] -= 1
            updated[a]["store"] -= 1
            updated[b]["store"] += 1
            flux.append([a, b, 1])
    for key, p in parts.items():
        x, y = p["site"]
        site = x + WIDTH * y
        if p["role"] == "S":
            drive[key] = int(world["field"][site] > 0)
            if drive[key]:
                new["field"][site] -= 1
                updated[key]["store"] += 1
                flux.append(["water", key, 1])
        if p["role"] == "A" and drive[key] > 0 and remaining[key]:
            new["field"][site] += 1
            updated[key]["store"] -= 1
            flux.append([key, "water", 1])
        updated[key]["activity"] = int(drive[key] > 0)
    require(
        inventory(world) == inventory(new) and all(p["store"] >= 0 for p in updated.values()),
        "Unbalanced exchange",
    )
    return new, flux


def reconstruct(events, tick):
    integer(tick, 0, 1024)
    world = blank()
    for e in events:
        integer(e["tick"], world["tick"], tick)
        while world["tick"] < e["tick"]:
            world, _ = advance(world)
        world = insert(world, e["specimen"], *e["offset"])
        require(digest(world["events"][-1]) == digest(e), "Changed insertion")
    while world["tick"] < tick:
        world, _ = advance(world)
    return world


def groups(parts):
    """Geometric estimate, independent of the authored bond graph."""
    pairs = []
    for k, p in parts.items():
        x, y = p["site"]
        for other, q in parts.items():
            u, v = q["site"]
            if k < other and (x - u) ** 2 + (y - v) ** 2 <= 5:
                pairs.append((k, other))
    return connected(parts, pairs)


def offspring(data):
    return specimen(**restore(data), stores=[0] * len(data["stores"]))


def replay(data, details):
    events = details["events"]
    require(events and events[-1]["specimen"] == data, "Wrong specimen")
    world = reconstruct(events, details["tick"])
    require(digest(world) == details["world_sha256"], "Target replay mismatch")
    return world
