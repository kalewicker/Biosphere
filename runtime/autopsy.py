"""Label-free plateau decisions on complete assembler event histories."""

from itertools import combinations
from random import Random
from statistics import fmean

from engines.assembler.world import ACTIONS, TICKS

from . import allocation
from .assembler import detect
from .plan import digest, require

SCREEN = tuple(range(101, 107))
BRANCH = 12
WINDOWS = (30, 36, 42, 48)
TIMINGS = ("fork", "start")


def plateau(rows):
    if any(r["stop"] != "horizon" for r in rows):
        return {"status": "stopped"}
    if len(rows) != len(SCREEN) or any(not r["instrument"] for r in rows):
        return {"status": "instrument_failure"}
    values = [r["levels"] for r in rows]
    if any(None in series or len(series) != len(WINDOWS) for series in values):
        return {"status": "insufficient_observations"}
    means = list(map(fmean, zip(*values)))
    base = [series[0] for series in values]
    spread = max(base) - min(base)
    totals = list(map(sum, zip(*values)))
    settled = max(totals[1:]) <= totals[0] + len(rows) * spread
    return {"status": "plateau" if settled else "growing", "means": means, "spread": spread}


def inspect(history):
    """Cross-check the tracker against a full census of balanced event trees."""
    require(len(history[0]) == 4, "missing initial census")
    result = detect(history, 2)
    live = {}
    heights = {}
    expected = {}
    for tick, events in enumerate(history):
        for event in events:
            parents = [live.pop(p["producer"]) for p in event["reads"]]
            kind = event["output"]
            if kind is None:
                continue
            if parents:
                a, b = parents
                require(a[1] == b[1] and min(tick - a[2], tick - b[2]) >= 3, "invalid join")
                require(kind == digest(["pair", *sorted([a[0], b[0]])]), "incorrect product")
            height = parents[0][1] + 1 if parents else 0
            require(heights.setdefault(kind, height) == height, "ambiguous type")
            live[event["id"]] = (kind, height, tick)
        for kind, height, born in live.values():
            if tick - born >= 2:
                expected.setdefault(kind, (height, tick))
    confirmed = {
        k: (v["confirmation"]["level"], v["confirmation"]["tick"])
        for k, v in result["types"].items()
        if v["confirmation"]
    }
    return {
        "instrument": expected == confirmed,
        "levels": [
            max((h for h, t in confirmed.values() if t <= clock), default=None) for clock in WINDOWS
        ],
        "history": digest(history),
        "prefix": digest(history[: BRANCH + 1]),
    }


def summary(rows):
    n = len(rows)
    wins = sum(min(r["gains"]) > 0 for r in rows)
    means = list(map(fmean, zip(*(r["gains"] for r in rows))))
    return {
        "n": n,
        "joint_wins": wins,
        "means": means,
        "passes": n >= 2 and 3 * wins >= 2 * n and min(means) >= 1,
    }


def utility(rows):
    vectors = [{"paired": min(r["gains"])} for r in rows]
    model = allocation.posterior({"vectors": vectors, "attempted": len(rows)}, "paired", 1)
    batch = {"counts": {"paired": 1}, "discovery": {"paired": 1}, "ticks": 2 * TICKS - BRANCH}
    return allocation.value({"paired": model}, batch, {"effect_weight": 1, "tick_price": 0})[
        "per_tick"
    ]


def screen(menu, compare):
    data = {action: [] for action in menu}
    decisions = []
    rng = Random(9001)

    def buy(action, method, scores):
        rows = data[action]
        row = compare(SCREEN[len(rows)], action)
        rows.append(row)
        decisions.append({"method": method, "values": scores, "actions": action, **row})

    for _ in range(2):
        for action in menu:
            buy(action, "coverage", {})
    for look in range(1, 9):
        scores = {a: utility(rows) for a, rows in data.items() if len(rows) < len(SCREEN)}
        randomize = look % 4 == 0
        selected = rng.choice(sorted(scores)) if randomize else max(sorted(scores), key=scores.get)
        buy(
            selected,
            "random" if randomize else "information",
            {"+".join(a): s for a, s in scores.items()},
        )
    ranks = {a: summary(rows) for a, rows in data.items()}
    eligible = [a for a in sorted(ranks) if ranks[a]["passes"]]
    chosen = max(eligible, key=lambda a: min(ranks[a]["means"]), default=None)
    return {
        "decisions": decisions,
        "summaries": {"+".join(a): r for a, r in ranks.items()},
        "chosen": chosen,
    }


def diagnose(request):
    """The request interface returns only a stop reason and public events."""
    parents = {}
    stages = []

    def parent(seed):
        if seed not in parents:
            stop, history = request(seed, (), "parent")
            row = {"stop": stop}
            if stop == "horizon":
                try:
                    row.update(inspect(history))
                except (TypeError, ValueError, KeyError, IndexError):
                    row["instrument"] = False
            parents[seed] = row
        return parents[seed]

    def sham(seed):
        base = parent(seed)
        require(base["stop"] == "horizon" and base["instrument"], "confirmation parent unavailable")
        if "sham" not in base:
            stop, history = request(seed, (), "fork")
            require(stop == "horizon" and digest(history) == base["history"], "sham diverged")
            base["sham"] = digest(history)
        return base

    def compare(seed, actions):
        base = sham(seed)
        gains = []
        evidence = {}
        for timing in TIMINGS:
            stop, history = request(seed, actions, timing)
            require(stop == "horizon", "incomplete treatment")
            row = inspect(history)
            require(
                row["instrument"] and (timing != "fork" or row["prefix"] == base["prefix"]),
                "invalid treatment",
            )
            require(None not in (row["levels"][-1], base["levels"][-1]), "unmeasurable arm")
            gains.append(row["levels"][-1] - base["levels"][-1])
            evidence[timing] = row
        return {"seed": seed, "gains": gains, **evidence}

    gate = plateau([parent(seed) for seed in SCREEN])
    report = {"gate": gate, "parents": parents, "stages": stages, "diagnosis": None}
    if gate["status"] != "plateau":
        return report
    for seed in SCREEN:
        sham(seed)
    for size, first in ((1, 201), (2, 301)):
        stage = screen(list(combinations(ACTIONS, size)), compare)
        stages.append(stage)
        if stage["chosen"]:
            rows = [compare(seed, stage["chosen"]) for seed in range(first, first + 6)]
            stage["confirmation"] = {"rows": rows, **summary(rows)}
            if stage["confirmation"]["passes"]:
                report["diagnosis"] = "+".join(stage["chosen"])
                return report
    report["diagnosis"] = "unexplained"
    return report
