"""S05 timing, spatial availability and paired contrasts."""

from fractions import Fraction
from itertools import pairwise, product

from benchmarks.scaling_analysis import tails
from engines.chemistry.parallel import ARMS, CAPACITY, END, PORTS, RELEASE, SIZE
from runtime.plan import require

SEEDS = range(5101, 5133)
KEYS = list(product(SEEDS, ARMS))
METRICS = [
    "third",
    "fourth",
    "types",
    "peak",
    "present",
    "success",
    "duration",
    "longest",
    "same_chamber",
    "same_tile",
    "spanning",
    "matched",
    "products",
    "survived",
    "censored",
    "transfers",
    "moved",
    "bonds",
    "cuts",
]


def intervals(ticks):
    spans = []
    for t in ticks:
        if spans and t == spans[-1][1] + 1:
            spans[-1][1] = t
        else:
            spans.append([t, t])
    return spans


def availability(frames, levels):
    # The post-reaction census at t supplies the potential partners at t+1.
    active = []
    present = same_chamber = same_tile = peak = 0
    for t, nodes in frames:
        names = set()
        chambers = {}
        tiles = {}
        for n in nodes:
            name = n["type"]
            info = levels[n["chamber"]].get(name)
            if info and info["level"] == 3 and info["tick"] <= t:
                names.add(name)
                chambers.setdefault(n["chamber"], set()).add(name)
                tiles.setdefault((n["chamber"], n["tile"]), set()).add(name)
        if t == END:
            terminal = len(names)
            continue
        peak = max(peak, len(names))
        present += bool(names)
        if len(names) > 1:
            active.append(t)
            same_chamber += any(len(k) > 1 for k in chambers.values())
            same_tile += any(len(k) > 1 for k in tiles.values())
    spans = intervals(active)
    return {
        "peak": peak,
        "present": present,
        "success": int(bool(active)),
        "terminal": terminal,
        "intervals": spans,
        "duration": len(active),
        "longest": max((b - a + 1 for a, b in spans), default=0),
        "same_chamber": same_chamber,
        "same_tile": same_tile,
        "spanning": int(any(a <= RELEASE < b for a, b in spans)),
    }


def decision(d):
    require(len(d) == len(SEEDS), "missing blocks")
    wins = sum(x > 0 for x in d)
    losses = sum(x < 0 for x in d)
    _, p = tails(wins + losses, wins, Fraction(1, 2))
    mean = sum(d) / len(d)
    return {
        "differences": list(map(float, d)),
        "mean": float(mean),
        "wins": wins,
        "losses": losses,
        "ties": len(d) - wins - losses,
        "p_upper": float(p),
        "passed": mean >= Fraction(1, 10) and p <= Fraction(1, 40),
    }


def check(r):
    arm = r["key"][1]
    stock = 2 * CAPACITY[arm[0]]
    require(
        all(type(r[k]) is int and r[k] >= 0 for k in [*METRICS, "terminal", "slots"]),
        "invalid count",
    )
    require(
        r["slots"] == SIZE * END and 0 <= r["bonds"] - r["cuts"] == r["final_bonds"] < stock,
        "reaction mismatch",
    )
    clocks = {"I": 0, "D": END - RELEASE, "C": END}[arm[1]]
    require(
        r["transfers"] <= PORTS * clocks and r["transfers"] <= r["moved"] <= stock * r["transfers"],
        "invalid exchange",
    )
    for k, name in (("third", "first"), ("fourth", "first_four")):
        t = r[name]
        require(r[k] == int(t is not None) and (t is None or 2 <= t <= END), "invalid endpoint")
    require(
        r["third"] == int(r["types"] > 0)
        and r["types"] >= max(r["terminal"], r["peak"])
        and r["matched"] >= r["products"] >= r["survived"] + r["censored"]
        and r["survived"] >= r["fourth"]
        and (not r["matched"] or r["success"]),
        "inconsistent progress",
    )
    events = r["encounters"]
    require(
        len(events) == r["matched"]
        and sum(bool(e["child"]) for e in events) == r["products"]
        and sum(e["fate"] == "survived" for e in events) == r["survived"]
        and sum(e["fate"] == "censored" for e in events) == r["censored"],
        "invalid encounter totals",
    )
    for e in events:
        a, b = e["parents"]
        require(
            a != b
            and (a[-1] != b[0]) == bool(e["child"]) == (e["fate"] != "blocked")
            and any(start <= e["tick"] - 1 <= stop for start, stop in r["intervals"]),
            "invalid pair",
        )
    spans = r["intervals"]
    require(
        all(0 <= a <= b < END for a, b in spans)
        and all(b + 1 < c for (_, b), (c, _) in pairwise(spans)),
        "invalid intervals",
    )
    require(
        r["success"] == int(bool(spans)) == int(r["peak"] >= 2)
        and r["duration"] == sum(b - a + 1 for a, b in spans)
        and r["longest"] == max((b - a + 1 for a, b in spans), default=0)
        and r["spanning"] == int(any(a <= RELEASE < b for a, b in spans))
        and END >= r["present"] >= r["duration"] >= r["same_chamber"] >= r["same_tile"],
        "invalid overlap",
    )
    require((r["local"] is not None) == (arm[1] == "I"), "missing isolation audit")


def summarize(rows):
    require([tuple(r["key"]) for r in rows] == KEYS, "incomplete or reordered roster")
    for r in rows:
        check(r)
    capacity = []
    delay = []
    for seed in SEEDS:
        block = {r["key"][1]: r for r in rows if r["key"][0] == seed}
        require(len({tuple(r["nested"]) for r in block.values()}) == 1, "unmatched inventories")
        for c in CAPACITY:
            require(len({block[c + s]["initial"] for s in "ICD"}) == 1, "unpaired grids")
            require(block[c + "I"]["prefix"] == block[c + "D"]["prefix"], "release prefix mismatch")
        y = {k: r["success"] for k, r in block.items()}
        capacity.append(Fraction(sum(y["H" + s] - y["L" + s] for s in "ICD"), 3))
        delay.append(Fraction(sum(y[c + "D"] - y[c + "C"] for c in CAPACITY), 2))
    arms = {}
    for arm in ARMS:
        group = [r for r in rows if r["key"][1] == arm]
        totals = {k: sum(r[k] for r in group) for k in METRICS}
        totals["max_run"] = max(r["longest"] for r in group)
        totals["max_peak"] = max(r["peak"] for r in group)
        totals["terminal_overlap"] = sum(r["terminal"] >= 2 for r in group)
        if arm[1] == "I":
            totals["both_local"] = sum(
                all(t is not None for t in r["local"]["first"]) for r in group
            )
            totals["local_overlap"] = sum(r["local"]["success"] for r in group)
            totals["local_disagreement"] = sum(r["local"]["success"] != r["success"] for r in group)
        arms[arm] = totals
    return {"arms": arms, "capacity": decision(capacity), "delay": decision(delay)}
