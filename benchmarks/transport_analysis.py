"""Registered S02 factorial contrasts. Never treat arms as independent samples."""

from collections import Counter
from fractions import Fraction
from itertools import product
from statistics import fmean

from benchmarks.scaling_analysis import tails
from engines.chemistry.transport import FACTORS, STEPS, STOCK
from runtime.plan import require

SEEDS = range(2101, 2117)
ARMS = tuple(f"{n:04b}" for n in range(16))
KEYS = list(product(SEEDS, ARMS))
COUNTS = (
    "one",
    "distinct",
    "adjacent",
    "matched",
    "compatible",
    "products",
    "survived",
    "censored",
    "hot",
    "cold",
    "heat_moved",
    "extra_hops",
    "vetoes",
    "bond",
    "cleave",
)
METRICS = ("success", "depth", "novelty", *COUNTS)


def decision(deltas):
    require(len(deltas) == len(SEEDS), "missing block")
    wins = sum(x > 0 for x in deltas)
    losses = sum(x < 0 for x in deltas)
    _, p = tails(wins + losses, wins, Fraction(1, 2))
    mean = sum(deltas) / len(deltas)
    return {
        "mean": float(mean),
        "wins": wins,
        "losses": losses,
        "ties": len(deltas) - wins - losses,
        "p_upper": float(p),
        "established": mean >= Fraction(1, 10) and p <= Fraction(1, 80),
    }


def check(r):
    arm = r["key"][1]
    require(all(type(r[k]) is int and r[k] >= 0 for k in METRICS), "invalid measurements")
    require(
        r["success"] == int(r["depth"] >= 3) == int(r["first"] is not None)
        and (not r["success"] or (2 <= r["first"] <= STEPS and r["survived"] > 0)),
        "invalid level-three outcome",
    )
    require(
        STEPS >= r["one"] >= r["distinct"] >= r["adjacent"] >= 0
        and r["matched"] >= r["compatible"] == r["products"] >= r["survived"] + r["censored"]
        and (not r["matched"] or r["adjacent"] > 0)
        and r["products"] <= r["bond"]
        and 0 <= r["bond"] - r["cleave"] == r["final_bonds"] < STOCK
        and r["cleave"] + r["vetoes"] <= r["hot"],
        "inconsistent opportunity census",
    )
    for i, k in enumerate(("heat_moved", "extra_hops", "vetoes")):
        require(arm[i] == "1" or r[k] == 0, "inactive intervention")


def summarize(rows):
    require([tuple(r["key"]) for r in rows] == KEYS, "incomplete or reordered cohort")
    for r in rows:
        check(r)
    blocks = {s: [r for r in rows if r["key"][0] == s] for s in SEEDS}
    require(
        all(len({r["initial"] for r in block}) == 1 for block in blocks.values()), "unmatched grids"
    )
    factors = {}
    for i, name in enumerate(FACTORS):

        def delta(block, k, index=i):
            return Fraction(sum((1 if r["key"][1][index] == "1" else -1) * r[k] for r in block), 8)

        d = [delta(b, "success") for b in blocks.values()]
        factors[name] = {
            "primary": decision(d),
            "seed_differences": list(map(float, d)),
            "descriptive": {k: fmean(delta(b, k) for b in blocks.values()) for k in METRICS[1:]},
        }
    arms = {}
    for arm in ARMS:
        group = [r for r in rows if r["key"][1] == arm]
        arms[arm] = {
            "depth_histogram": dict(Counter(str(r["depth"]) for r in group)),
            "totals": {k: sum(r[k] for r in group) for k in METRICS},
        }
    return {
        "factors": factors,
        "arms": arms,
        "positives": [[*r["key"], r["first"]] for r in rows if r["success"]],
    }
