"""Finite planted construction worlds. Only the event stream goes to the detector."""

from collections import Counter, defaultdict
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


def joiner(seed, probability, channel):
    """A feed-driven reactor. A disconnected input provides empty batches."""
    return _run("receiver", seed, probability, iter(channel))


def _run(world, seed, probability, channel):
    integer(seed, 0)
    require(type(probability) in (int, float) and 0 <= probability <= 1, "invalid probability")
    live = {}
    kinds = set()
    ledger = {}
    depths = {}
    history = []
    stats = Counter()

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
                "end": TICKS + 1,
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

    for tick in range(TICKS + 1):
        events = []
        history.append(events)
        for key in list(live):
            roll = draw("decay", key)
            if roll < (0.50 if world == "decay" else 0.02):
                if roll >= 0.02:
                    stats["extra_decay"] += 1
                emit("decay", [key])
        if world != "maker":
            for a, b in pairs(seed, tick, live, ledger):
                stats["offers"] += 1
                if world == "timer" and tick >= 16:
                    stats["disabled"] += 1
                    continue
                if world == "scheduler" and stats["offers"] % 16:
                    stats["starved"] += 1
                    continue
                if draw("join", a, b) >= probability:
                    continue
                kind = digest(["pair", *sorted((live[a], live[b]))])
                if world == "types" and kind not in kinds and len(kinds) >= 10:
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
            if world == "population" and len(live) >= 12:
                stats["feed_refused"] += 1
                continue
            emit("feed" if tick else "init", [], token, 0)
        stats["peak"] = max(stats["peak"], len(live))
    end = object()
    require(channel is None or next(channel, end) is end, "extra feed batch")
    return history, {"items": ledger, "depths": depths, "counters": dict(stats)}
