"""S04 paired inference, route accounting and encounter checks."""

from itertools import product

from benchmarks.compartment_analysis import decision
from engines.chemistry.exchange import ARMS, MINIMUM, SIZE, STEPS, STOCK
from runtime.plan import require

SEEDS = range(4101, 4149)
KEYS = list(product(SEEDS, ARMS))
BASE = [
    "level_three_types",
    "present",
    "higher_present",
    "success",
    "fourth",
    "slots",
    "cross",
    "occupied",
    "hot",
    "cold",
    "bond",
    "cleave",
    "hop",
    "cross_bond",
    "cross_cleave",
    "cross_hop",
    "hold",
    "exchanges",
    "small",
    "enrolled",
    "late",
    "alive",
    "resident",
]
STAGES = [
    "distinct",
    "together",
    "matched",
    "products",
    "survived",
    "censored",
    "new_types",
    "apart",
    "across",
]
METRICS = BASE + [prefix + k for prefix in ("", "higher_") for k in STAGES]


def tally(event, counts):
    level = event["level"]
    prefix = "" if level == 2 else "higher_"
    a, b = event["parents"]
    t = event["tick"]
    require(
        level in (2, 3) and 1 <= t <= STEPS and a["type"] != b["type"] and a["id"] != b["id"],
        "invalid parents",
    )
    for parent in (a, b):
        require(
            parent["level"] == level
            and 0 <= parent["birth"] < 16
            and 0 <= parent["tile"] < 16
            and parent["confirmed"] < t,
            "invalid origin",
        )
    compatible = a["type"][-1] != b["type"][0]
    fate = event["fate"]
    require(
        fate in ("blocked", "lost", "survived", "censored")
        and compatible == bool(event["child"]) == (fate != "blocked")
        and (fate != "censored" or t + 2 > STEPS)
        and (fate != "survived" or t + 2 <= STEPS)
        and (not event["new_type"] or fate == "survived"),
        "invalid encounter",
    )
    counts[prefix + "matched"] += 1
    counts[prefix + "apart"] += a["birth"] != b["birth"]
    counts[prefix + "across"] += a["tile"] != b["tile"]
    counts[prefix + "products"] += compatible
    counts[prefix + "survived"] += fate == "survived"
    counts[prefix + "censored"] += fate == "censored"
    counts[prefix + "new_types"] += event["new_type"]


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
        and r["slots"]
        >= r["cross"]
        >= sum(r[k] for k in ("cross_bond", "cross_hop", "cross_cleave", "hold"))
        and r["slots"] >= r["occupied"] + r["hot"] + r["cold"]
        and r["hot"] >= r["cleave"] >= r["cross_cleave"]
        and r["occupied"] >= r["bond"] >= r["cross_bond"]
        and r["hop"] >= r["cross_hop"]
        and r["bond"] - r["cleave"] == r["final_bonds"] < STOCK,
        "reaction mismatch",
    )
    require(
        r["enrolled"] - r["late"] >= r["alive"] >= r["resident"] and r["small"] <= r["exchanges"],
        "persistence mismatch",
    )
    require(
        (arm in MINIMUM or not r["exchanges"])
        and (arm != "P" or not r["small"])
        and (arm in ("B", "EB", "U") or not r["cross"])
        and (arm == "U" or not (r["cross_hop"] or r["cross_cleave"]))
        and (arm in ("B", "EB") or not r["hold"])
        and (arm not in ("S", "B") or r["resident"] == r["alive"]),
        "transport leakage",
    )
    expected = {k: 0 for k in METRICS}
    for event in r["encounters"]:
        tally(event, expected)
        if arm in ("S", "B"):
            require(all(p["birth"] == p["tile"] for p in event["parents"]), "unexpected migration")
    for prefix, first in (("", "first"), ("higher_", "first_four")):
        require(
            STEPS >= r[prefix + "present"] >= r[prefix + "distinct"] >= r[prefix + "together"],
            "clock mismatch",
        )
        for k in STAGES[2:]:
            require(expected[prefix + k] == r[prefix + k], "encounter mismatch")
        times = [
            e["tick"] + 2
            for e in r["encounters"]
            if e["new_type"] and e["level"] == (3 if prefix else 2)
        ]
        require(min(times, default=None) == r[first], "first integration mismatch")


def summarize(rows):
    require([tuple(r["key"]) for r in rows] == KEYS, "incomplete or reordered roster")
    for r in rows:
        check(r)
    isolated = []
    combined = []
    for seed in SEEDS:
        group = [r for r in rows if r["key"][0] == seed]
        require(len({r["initial"] for r in group}) == 1, "unpaired grids")
        require(
            len({r["cross"] for r in group if r["key"][1] in ("U", "B", "EB")}) == 1,
            "unmatched open geometry",
        )
        y = {r["key"][1]: r["success"] for r in group}
        isolated.append(y["E"] - y["S"])
        combined.append(y["EB"] - y["B"])
    arms = {a: {k: sum(r[k] for r in rows if r["key"][1] == a) for k in METRICS} for a in ARMS}
    return {
        "arms": arms,
        "isolated": decision(isolated),
        "combined": decision(combined),
        "positives": [[*r["key"], r["first"], r["first_four"]] for r in rows if r["success"]],
    }
