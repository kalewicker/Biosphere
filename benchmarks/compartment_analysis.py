"""S03 seed-block decisions and checks on measured exposure."""

from fractions import Fraction
from itertools import product

from benchmarks.scaling_analysis import tails
from engines.chemistry.compartments import CONTROLS, GATES, SIZE
from engines.chemistry.transport import STEPS, STOCK
from runtime.plan import require

SEEDS = range(3101, 3149)
ARMS = (*CONTROLS, *GATES)
KEYS = list(product(SEEDS, ARMS))
METRICS = [
    "success",
    "fourth",
    "slots",
    "cross",
    "occupied",
    "hot",
    "cold",
    "bond",
    "cleave",
    "distinct",
    "together",
    "matched",
    "products",
    "survived",
    "censored",
    "enrolled",
    "late",
    "alive",
    "resident",
]


def decision(d):
    require(len(d) == len(SEEDS), "missing blocks")
    wins = sum(x > 0 for x in d)
    losses = sum(x < 0 for x in d)
    _, p = tails(wins + losses, wins, Fraction(1, 2))
    mean = Fraction(sum(d), len(d))
    return {
        "differences": d,
        "mean": float(mean),
        "wins": wins,
        "losses": losses,
        "ties": len(d) - wins - losses,
        "p_upper": float(p),
        "passed": mean >= Fraction(1, 10) and p <= Fraction(1, 40),
    }


def check(r):
    arm = r["key"][1]
    require(
        all(type(r[k]) is int and r[k] >= 0 for k in [*METRICS, "depth", "final_bonds"]),
        "invalid count",
    )
    for name, k, rank in (("first", "success", 3), ("first_four", "fourth", 4)):
        t = r[name]
        require(
            r[k] == int(r["depth"] >= rank) == int(t is not None)
            and (t is None or (type(t) is int and 2 <= t <= STEPS)),
            "invalid endpoint",
        )
    require(not r["fourth"] or r["first_four"] > r["first"], "invalid progression")
    require(
        r["slots"] == STEPS * SIZE // 2
        and r["slots"] >= r["cross"]
        and r["slots"] >= r["occupied"] + r["hot"] + r["cold"]
        and r["hot"] >= r["cleave"]
        and r["occupied"] >= r["bond"] >= r["products"]
        and r["bond"] - r["cleave"] == r["final_bonds"] < STOCK,
        "reaction mismatch",
    )
    require(
        STEPS >= r["distinct"] >= r["together"]
        and r["occupied"] >= r["matched"] >= r["products"] >= r["survived"] + r["censored"]
        and r["survived"] >= r["success"]
        and r["enrolled"] - r["late"] >= r["alive"] >= r["resident"],
        "invalid precursor counts",
    )
    require(
        0 <= r["open_ticks"] <= STEPS
        and (arm == "C25" or r["open_ticks"] == (0 if arm == "C0" else STEPS)),
        "invalid gate",
    )
    if arm == "C0":
        require(r["cross"] == 0 and r["resident"] == r["alive"], "sealed leakage")


def summarize(rows):
    require([tuple(r["key"]) for r in rows] == KEYS, "incomplete or reordered roster")
    for r in rows:
        check(r)
    interaction = []
    confinement = []
    for seed in SEEDS:
        group = [r for r in rows if r["key"][0] == seed]
        require(len({r["initial"] for r in group}) == 1, "unpaired grids")
        require(
            len({r["cross"] for r in group if r["key"][1] in (*CONTROLS, "C100")}) == 1,
            "unmatched open geometry",
        )
        y = {r["key"][1]: r["success"] for r in group}
        interaction.append((y["DG"] - y["DL"]) - (y["G"] - y["L"]))
        confinement.append(y["C25"] - y["C100"])
    arms = {
        a: {k: sum(r[k] for r in rows if r["key"][1] == a) for k in [*METRICS, "open_ticks"]}
        for a in ARMS
    }
    return {
        "arms": arms,
        "interaction": decision(interaction),
        "confinement": decision(confinement),
        "positives": [[*r["key"], r["first"], r["first_four"]] for r in rows if r["success"]],
    }
