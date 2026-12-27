"""Finite planted construction worlds. Only the event stream goes to the detector."""

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass

from runtime.plan import digest, integer, require

FAULTS = ("population", "decay", "types", "scheduler", "timer")
WORLDS = ("intact", *FAULTS, "maker", "joiner", "connected")
TICKS = 48
MATURITY = 2
ATOMS = tuple(digest(["atom", slot]) for slot in range(4))


@dataclass(frozen=True)
class Token:
    identity: str
    kind: str


def maker(seed, tick):
    for slot in range(4):
        yield Token(digest(["feed", seed, tick, slot]), ATOMS[slot])


def pairs(seed, tick, live, ledger):
    """Give each mature survivor at most one distinct-type partner."""
    groups = defaultdict(list)
    for key in live:
        item = ledger[key]
        if tick - item["born"] > MATURITY:
            groups[item["level"]].append(key)
    for level in sorted(groups):
        pool = sorted(groups[level], key=lambda k: digest([seed, tick, "order", k]))
        while pool:
            a = pool.pop()
            b = next((k for k in reversed(pool) if live[k] != live[a]), None)
            if b is None:
                break
            pool.remove(b)
            yield sorted((a, b))


def simulate(world, seed, probability):
    require(world in WORLDS, "unknown assembler world")
    if world in ("connected", "joiner"):
        channel = (tuple(maker(seed, t)) if world == "connected" else () for t in range(TICKS + 1))
        return joiner(seed, probability, channel)
    return _run(world, seed, probability, None)


def joiner(seed, probability, channel, *, horizon=TICKS):
    """A feed-driven reactor. A disconnected input provides empty batches."""
    return _run("receiver", seed, probability, iter(channel), horizon=horizon)


def isolated_source(seed, channel, horizon):
    """Keep output tokens in a non-joining inventory for a solo assay."""
    return _run("maker", seed, 1, iter(channel), horizon=horizon)


ACTIONS = ("capacity", "protection", "diversity", "throughput")


def checkpoint(world, seed, tick):
    """Capture the complete post-census state, including scheduler phase."""
    require(world in (*FAULTS, "intact"), "unsupported checkpoint world")
    integer(tick, 0, TICKS - 1)
    return _run(world, seed, 1, None, until=tick)


def fork(state, changes=()):
    return _run(state["world"], state["seed"], 1, None, state=state, changes=changes)


def start(world, seed, changes=()):
    require(world in (*FAULTS, "intact"), "unsupported assembler world")
    return _run(world, seed, 1, None, changes=changes)


def _run(world, seed, probability, channel, *, until=None, state=None, changes=(), horizon=TICKS):
    integer(seed, 0)
    integer(horizon, 1, TICKS)
    require(type(probability) in (int, float) and 0 <= probability <= 1, "invalid probability")
    require(len(changes) == len(set(changes)) and set(changes) <= set(ACTIONS), "invalid actions")
    capacity = (12 if world == "population" else 256) * (4 if "capacity" in changes else 1)
    diversity = (10 if world == "types" else 256) * (4 if "diversity" in changes else 1)
    decay = (0.50 if world == "decay" else 0.02) / (25 if "protection" in changes else 1)
    stride = 16 if world == "scheduler" and "throughput" not in changes else 1
    if state is None:
        live, ledger, depths, history, stats = {}, {}, {}, [], Counter()
    else:
        live, ledger, depths, history, stats = deepcopy(state["snapshot"])
    kinds = {item["kind"] for item in ledger.values()}

    def draw(channel, *keys):
        return int(digest([seed, tick, channel, *keys])[:13], 16) / 2**52

    def emit(op, parents, token=None, level=None):
        eid = token.identity if token else digest([seed, tick, op, parents])
        # All leaves of a balanced tree are level steps away. A post-init
        # leaf adds one feed event. Decay adds one terminal event.
        fed = op == "feed" or any(ledger[p]["fed"] for p in parents)
        depths[eid] = level + int(fed) if token else ledger[parents[0]]["level"] + int(fed) + 1
        for p in parents:
            del live[p]
            ledger[p]["end"] = tick
        if token:
            kinds.add(token.kind)
            live[eid] = token.kind
            ledger[eid] = {
                "kind": token.kind,
                "born": tick,
                "end": horizon + 1,
                "level": level,
                "fed": fed,
                "parents": parents,
            }
        events.append(
            {
                "id": eid,
                "key": [tick, op],
                "reads": [{"producer": p} for p in parents],
                "rivals": [],
                "output": token.kind if token else None,
            }
        )
        stats[op] += 1

    for tick in range(len(history), (horizon if until is None else until) + 1):
        events = []
        history.append(events)
        for key in list(live):
            roll = draw("decay", key)
            if roll < decay:
                if roll >= 0.02:
                    stats["extra_decay"] += 1
                emit("decay", [key])
        if world != "maker":
            for a, b in pairs(seed, tick, live, ledger):
                stats["offers"] += 1
                if world == "timer" and tick >= 16:
                    stats["disabled"] += 1
                    continue
                if stats["offers"] % stride:
                    stats["starved"] += 1
                    continue
                if draw("join", a, b) >= probability:
                    continue
                kind = digest(["pair", *sorted((live[a], live[b]))])
                if kind not in kinds and len(kinds) >= diversity:
                    stats["type_refused"] += 1
                    continue
                child = Token(digest(["birth", seed, tick, a, b]), kind)
                emit("join", [a, b], child, ledger[a]["level"] + 1)
        # In the split world the channel carries only opaque identity and type.
        if channel is None:
            incoming = maker(seed, tick)
        else:
            incoming = next(channel, None)
            require(isinstance(incoming, tuple) and len(incoming) <= 4, "invalid feed batch")
            stats["transferred"] += len(incoming)
        for token in incoming:
            require(
                isinstance(token, Token)
                and isinstance(token.identity, str)
                and token.identity
                and token.identity not in depths
                and token.kind in ATOMS,
                "invalid or duplicate feed token",
            )
            if len(live) >= capacity:
                stats["feed_refused"] += 1
                continue
            emit("feed" if tick else "init", [], token, 0)
        stats["peak"] = max(stats["peak"], len(live))
    if until is not None:
        return {"world": world, "seed": seed, "snapshot": (live, ledger, depths, history, stats)}
    end = object()
    require(channel is None or next(channel, end) is end, "extra feed batch")
    return history, {"items": ledger, "depths": depths, "counters": dict(stats)}
