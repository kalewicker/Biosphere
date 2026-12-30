"""Integer clocks with a one-exchange command delay and exact rational state."""

import json
from dataclasses import dataclass
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path

from .ledger import Request, require, settle, spend

profile = (Path(__file__).resolve().parents[2] / "examples/coupled-e08.json").read_bytes()
require(
    sha256(profile).hexdigest()
    == "eccddfb35c2b2847a5c1722444ae2133071b2c21bf56247c2032380977d1cc39",
    "changed E08-v1 profile",
)
DESIGN = json.loads(profile)
N = DESIGN["side"]
CLOCK = DESIGN["periods"]
CAP = DESIGN["capacity"]
ARMS = DESIGN["arms"]
STOP = DESIGN["stop"]
SHOCK = DESIGN["shock_tick"]
SOURCE = Q(DESIGN["source_per_cell"])
RING = ((-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0))


@dataclass(frozen=True)
class Agent:
    store: Q = Q(0)
    tokens: int = 0
    radius: int = 1
    command: Q = Q(1, 8)


@dataclass(frozen=True)
class World:
    arm: str
    tick: int
    field: tuple
    agents: tuple


def initial(arm):
    require(arm in ARMS, "unknown treatment")
    # Shared horizontal resource gradient, with a scarce contested column.
    field = tuple(Q(1, 4) if i % N == 4 else Q(1 + i % N, 4) for i in range(N * N))
    agents = () if arm == "empty" else tuple(Agent() for _ in DESIGN["centers"])
    return World(arm, 0, field, agents)


def sites(index, radius):
    x, y = DESIGN["centers"][index]
    return tuple((y + radius * dy) * N + x + radius * dx for dx, dy in RING)


def diffuse(field):
    # Periodic five-point stencil. Each column and row of the operator sums to one.
    for i, value in enumerate(field):
        y, x = divmod(i, N)
        adjacent = (
            field[y * N + (x - 1) % N]
            + field[y * N + (x + 1) % N]
            + field[(i - N) % (N * N)]
            + field[(i + N) % (N * N)]
        )
        yield (12 * value + adjacent) / 16 + SOURCE


def step(world, pool=None, reverse=False, *, scheduled_shock=True):
    arm, old, agents = world.arm, world.field, world.agents
    t = world.tick + 1
    require(t <= STOP, "end of study")
    requests, commands = [], []
    for i, a in enumerate(agents):
        ports = sites(i, a.radius)
        command = a.command
        if t % CLOCK["regulator"] == 0:
            mean = sum(old[j] for j in ports) / len(ports)
            # One threshold unit, evaluated on committed state only.
            command = Q(1, 4) if mean - a.store / 16 >= 1 else Q(1, 16)
            if arm == "constant":
                command = Q(1, 8)
        commands.append(command)
        amount = min(a.command, Q(CAP - a.store, len(ports)))
        if arm != "no_transport":
            requests.extend(Request(j, i, k, amount) for k, j in enumerate(ports))
    if arm == "shuffled" and t % CLOCK["regulator"] == 0:
        commands.reverse()  # unique two-agent derangement
    if reverse:
        requests.reverse()
    stores = tuple(a.store for a in agents)
    cleared, received, rows = settle(old, stores, CAP, requests, pool)
    updated = []
    consumed = 0
    for i, a in enumerate(agents):
        # Each complete unit processed leaves the world. Tokens count events only.
        cost = min(2, int(received[i])) if t % CLOCK["tokens"] == 0 else 0
        consumed += cost
        radius = a.radius
        if arm != "frozen" and t % CLOCK["particles"] == 0:
            radius = 2 if a.tokens >= 4 else 1
        updated.append(Agent(spend(received[i], cost), a.tokens + cost, radius, commands[i]))
    field = tuple(diffuse(cleared))
    loss = Q(0)
    if scheduled_shock and t == SHOCK:
        loss = sum(field) * Q(DESIGN["shock_fraction"])
        field = tuple(v * (1 - Q(DESIGN["shock_fraction"])) for v in field)
    before = sum(old) + sum(stores)
    after = sum(field) + sum(a.store for a in updated)
    residual = before + SOURCE * N * N - consumed - loss - after
    require(residual == 0 and min(field) >= 0, "world balance")
    ledger = {
        "before": before,
        "source": SOURCE * N * N,
        "processed": consumed,
        "shock": loss,
        "after": after,
        "residual": residual,
        "transferred": sum(received) - sum(stores),
    }
    transfers = [
        {
            "id": f"{arm}/{t}/{r.agent}/{r.port}",
            "cell": r.cell,
            "agent": r.agent,
            "port": r.port,
            "requested": r.amount,
            "accepted": row.accepted,
        }
        for row in rows
        for r in (row.request,)
    ]
    return World(arm, t, field, tuple(updated)), {"ledger": ledger, "transfers": transfers}
