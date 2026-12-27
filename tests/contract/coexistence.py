"""S05 bridges, histories, endpoint boundaries and paired decisions."""

import json
import sys
from fractions import Fraction
from itertools import islice
from math import comb
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.coexistence import encounters, verify
from benchmarks.coexistence_analysis import availability, decision, summarize
from engines.chemistry import exchange, parallel, world


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid S05 data accepted")


assert [parallel.connected("D", t) for t in (0, 1, 96, 97, 192)] == [
    False,
    False,
    False,
    True,
    True,
]
assert not parallel.connected("I", 97) and parallel.connected("C", 1)


def cell(i, atoms, entity):
    return {"site": i, "entity": entity, "atoms": atoms, "heat": max(0, len(atoms) - 1)}


# A vacancy on either side permits transfer. Paired chains and their heat stay put.
states = [
    {0: cell(0, ["A1", "B1"], "ab"), 1: cell(1, [], None), 2: cell(2, ["A2"], "a")},
    {0: cell(0, [], None), 1: cell(1, ["C1"], "c"), 2: cell(2, ["B2"], "b")},
]
inventory = sorted(world.inventory(states[0]) + world.inventory(states[1]))
ledger = parallel.audit(states, inventory)
with patch.object(world, "order", return_value=[0, 1, 2]):
    transfers = parallel.bridge(states, 9, 1)
assert len(transfers) == 2 and all(not e["births"] and not e["deaths"] for e in transfers)
assert states[1][0]["entity"] == "ab" and states[0][1]["entity"] == "c"
assert states[0][0]["heat"] == 1 and states[1][0]["heat"] == 0
assert states[0][2]["entity"] == "a" and states[1][2]["entity"] == "b"
assert parallel.audit(states, inventory) == ledger

# Identity of both chamber histories against S04-E, outside the new cohort.
for chamber, s in enumerate((4101, 14101)):
    isolated = parallel.layers(4101, "LI")
    reference = islice(exchange.layers(s, "E"), parallel.END + 1)
    for (tick, layer), (t, ref) in zip(isolated, reference, strict=True):
        assert tick == t and layer["chambers"][chamber] == ref["events"]
        assert not layer["bridge"]


def node(kind, chamber, tile):
    return {"type": kind, "chamber": chamber, "tile": tile}


a = node("AB", 0, 0)
b = node("CA", 1, 0)
levels = {k: {"level": 3, "tick": 96} for k in ("AB", "CA")}
frames = [
    (95, [a, b]),
    (96, [a, b]),
    (97, [a, node("CA", 0, 1)]),
    (98, [a, node("AB", 1, 0)]),
    (99, [a, node("CA", 0, 0)]),
    (192, [a, b]),
]
sample = availability(frames, [levels, levels])
assert sample["intervals"] == [[96, 97], [99, 99]] and sample["spanning"]
assert sample["longest"] == 2 and sample["duration"] == 3
assert sample["same_chamber"] == 2 and sample["same_tile"] == 1
assert sample["peak"] == sample["terminal"] == 2
assert not availability(frames[-1:], [levels, levels])["success"]
assert not availability([frames[1], frames[-1]], [levels, {}])["success"]

# A same-clock type cannot participate in the reaction that confirmed it.
pairs = [(96, "AB", "CA", "early"), (97, "AB", "CA", "x"), (191, "AB", "CA", "y")]
events = encounters(pairs, levels, [(99, [{"entity": "x"}]), (192, [{"entity": "y"}])])
assert [e["fate"] for e in events] == ["survived", "censored"]
assert decision([0] * 32)["p_upper"] == 1
assert not decision([1] * 5 + [0] * 27)["passed"]
assert decision([1] * 6 + [0] * 26)["passed"]
assert not decision([Fraction(1, 3)] * 6 + [0] * 26)["passed"]
reject(decision, [1] * 31)

path = ROOT / "benchmarks/receipts/coexistence-s05.json"
verify(path)
rows = json.loads(path.read_bytes())["rows"]
reject(summarize, rows[:-1])
reject(summarize, [rows[1], *rows[1:]])
for changes in (
    {"initial": "different"},
    {"prefix": "different"},
    {"nested": ["x", "y"]},
    {"slots": 0},
    {"transfers": 1},
    {"local": None},
    {"intervals": [[192, 192]]},
):
    reject(summarize, [{**rows[0], **changes}, *rows[1:]])

# Recompute signs and means from intervals independently of summary fields.
summary = summarize(rows)
for key, weights in (("capacity", [-1, -1, -1, 1, 1, 1]), ("delay", [0, -1, 1, 0, -1, 1])):
    differences = []
    for i in range(0, len(rows), 6):
        responses = [bool(r["intervals"]) for r in rows[i : i + 6]]
        differences.append(sum(w * y for w, y in zip(weights, responses, strict=True)))
    n = sum(bool(d) for d in differences)
    wins = sum(d > 0 for d in differences)
    result = summary[key]
    assert result["mean"] == sum(differences) / (32 * weights.count(1))
    assert result["p_upper"] == sum(comb(n, k) for k in range(wins, n + 1)) / 2**n
