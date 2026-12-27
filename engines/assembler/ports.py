"""Typed cable fixture. The search sees public samples and socket types."""

from itertools import permutations
from random import Random

from runtime.plan import require

from .world import ATOMS, isolated_source, joiner, maker

# Profiles are opaque to the selector. Slot order is independent at each end.
SOURCES = {"s0": (2, 0), "s1": (3, 1, 0, 2), "s2": (0,), "s3": (2, 0, 1)}
RECEIVERS = {
    "r0": ((2, 3, 1, 0), 0.125),
    "r1": ((3, 1, 2, 0), 0.015625),
    "r2": ((0, 2, 3, 1), 1.0),
    "r3": ((1, 0, 3, 2), 0.0625),
}
CABLES = tuple(permutations(range(4)))


def emit(profile, seed, tick):
    batch = tuple(maker(seed, tick))
    return tuple(batch[i] for i in SOURCES[profile])


def sockets(profile):
    return tuple(ATOMS[i] for i in RECEIVERS[profile][0])


def isolate(profile, seed, horizon):
    if profile in SOURCES:
        batches = [emit(profile, seed, t) for t in range(horizon + 1)]
        history, _ = isolated_source(seed, batches, horizon)
        return history, tuple(token.kind for token in batches[0]), ()
    history, _ = joiner(seed, RECEIVERS[profile][1], [()] * (horizon + 1), horizon=horizon)
    return history, (), sockets(profile)


def shuffle(seed):
    # A common uniform null across candidates, including accidental matches.
    return Random(f"shuffle:{seed}").choice(CABLES)


def connect(source, receiver, cable, interval, seed, horizon, *, reverse=False, rotate=False):
    require(tuple(cable) in CABLES and interval in (1, 2, 4), "invalid wiring or interval")
    target = sockets(receiver)
    batches = []
    offered = delivered = 0
    for t in range(horizon + 1):
        batch = emit(source, seed, t) if t % interval == 0 else ()
        accepted = tuple(token for i, token in enumerate(batch) if token.kind == target[cable[i]])
        if rotate and accepted:
            # Keep the shuffled quota and pulse times. Select a rotating subset
            # of the offered tokens and route each to its compatible socket.
            accepted = tuple(batch[(delivered + i) % len(batch)] for i in range(len(accepted)))
            require(all(token.kind in target for token in accepted), "unroutable token")
        offered += len(batch)
        delivered += len(accepted)
        # Ports route items, but input order follows the maker's birth slots.
        ordered = tuple(sorted(accepted, key=lambda token: ATOMS.index(token.kind)))
        batches.append(ordered[::-1] if reverse else ordered)
    history, _ = joiner(seed, RECEIVERS[receiver][1], batches, horizon=horizon)
    return history, {"offered": offered, "delivered": delivered, "rejected": offered - delivered}
