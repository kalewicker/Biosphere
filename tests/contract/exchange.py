"""S04 selective transport and encounter accounting."""

import json
import sys
from collections import Counter
from math import comb
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.exchange import diagnostics, trajectory, verify
from benchmarks.exchange_analysis import check, summarize
from engines.chemistry import world
from engines.chemistry.exchange import REFERENCE, bond_only, exchange


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid S04 data accepted")


def cell(i, atoms):
    return {
        "site": i,
        "heat": max(len(atoms) - 1, 0),
        "entity": str(i) if atoms else None,
        "atoms": [f"{a}-{i}-{n}" for n, a in enumerate(atoms)],
    }


# Chain length, vacancy and tile boundary all matter. The donor can be on either side.
for i, j in ((3, 4), (4, 3), (0, 15), (0, 240)):
    with patch.object(world, "edges", return_value=[(j, i) if i == 4 else (i, j)]):
        for length in (3, 4):
            state = {i: cell(i, "ABCA"[:length]), j: cell(j, "")}
            for minimum in (1, 4):
                after, events = exchange(state, 7, 1, minimum)
                assert len(events) == int(length >= minimum)
                assert after[i]["heat"] == length - 1 and after[j]["heat"] == 0
                if events:
                    assert not events[0]["births"] and not events[0]["deaths"]
                    assert (
                        after[j]["entity"] == state[i]["entity"]
                        and after[j]["atoms"] == state[i]["atoms"]
                    )
                    assert world.audit(after, world.inventory(state))["chains"] == 1
            assert not exchange({i: state[i], j: cell(j, "C")}, 7, 1, 1)[1]
with patch.object(world, "edges", return_value=[(0, 1)]):
    assert not exchange({0: cell(0, "AB"), 1: cell(1, "")}, 7, 1, 1)[1]

for op in ("hop", "cleave", "bond", "blocked"):
    for j in (2, 4):
        reads = [cell(3, "AB"), cell(j, "" if op in ("hop", "cleave") else "C")]
        candidate = {"key": [1, op, 7], "reads": reads}
        result = bond_only(candidate)
        if j == 4 and op in ("hop", "cleave"):
            assert result["key"][1] == "hold" and not result["births"] and not result["deaths"]
            for w, before in zip(result["writes"], reads, strict=True):
                assert all(w["after"][k] == v for k, v in before.items())
        else:
            assert result is candidate


def node(name, site):
    return {"entity": name, "site": site, "type": name}


# Distinguish birth tile from current tile. Ignore first confirmations on the
# encounter clock, retain blocked, destroyed, right-censored and surviving events.
def example(child, kind, last, rank, end=5):
    frames = [
        (
            t,
            [node("AB", 0), node(kind, 4)]
            if t < 3
            else ([node(child, 0)] if child and t <= last else []),
        )
        for t in range(end + 1)
    ]
    pairs = [[] for _ in frames]
    pairs[2] = pairs[3] = [((0, "AB"), (1, kind), child)]
    confirmed = {k: {"level": rank, "tick": 2} for k in ("AB", kind)}
    if child:
        confirmed[child] = {"level": rank + 1, "tick": 5}
    with patch("benchmarks.exchange.STEPS", end), patch("benchmarks.exchange_analysis.STEPS", end):
        events = diagnostics(frames, pairs, confirmed, Counter())
    assert len(events) == 1 and events[0]["tick"] == 3
    assert events[0]["parents"][1]["birth"] == 1 and events[0]["parents"][1]["tile"] == 0
    return events[0]


assert example("ABCA", "CA", 4, 2, 4)["fate"] == "censored"
assert example(None, "BC", 3, 2)["fate"] == "blocked"
assert example("ABCA", "CA", 4, 2)["fate"] == "lost"
assert example("ABCA", "CA", 5, 3)["new_type"]

receipts = ROOT / "benchmarks/receipts"
old = json.loads((receipts / "compartments-s03.json").read_bytes())["rows"]
for arm, refarm in REFERENCE.items():
    r = trajectory((3102, arm))
    ref = next(x for x in old if x["key"] == [3102, refarm])
    assert all(r[k] == ref[k] for k in (r.keys() & ref.keys()) - {"key"})

path = receipts / "exchange-s04.json"
verify(path)
rows = json.loads(path.read_bytes())["rows"]
reject(summarize, rows[:-1])
reject(summarize, [rows[1], *rows[1:]])
reject(summarize, [{**rows[0], "initial": "unmatched"}, *rows[1:]])
for arm, changes in (
    ("B", {"cross_hop": 1}),
    ("P", {"small": 1}),
    ("E", {"cross": 1}),
    ("S", {"exchanges": 1}),
    ("EB", {"slots": 0}),
):
    row = next(r for r in rows if r["key"][1] == arm)
    reject(check, {**row, **changes})
row = next(r for r in rows if r["encounters"])
reject(check, {**row, "encounters": []})

# Recompute decisions from the first-confirmation clocks without using the
# analysis module's binary endpoint or exact-tail helper.

summary = summarize(rows)
for contrast, enabled, control in (("isolated", "E", "S"), ("combined", "EB", "B")):
    by_arm = {
        arm: [int(r["first"] is not None) for r in rows if r["key"][1] == arm]
        for arm in (enabled, control)
    }
    d = [a - b for a, b in zip(by_arm[enabled], by_arm[control], strict=True)]
    n = d.count(1) + d.count(-1)
    p = sum(comb(n, k) for k in range(d.count(1), n + 1)) / 2**n
    result = summary[contrast]
    assert len(d) == 48 and result["differences"] == d
    assert result["p_upper"] == p and result["mean"] == sum(d) / 48
    assert result["passed"] == (sum(d) >= 5 and p <= 0.025)
