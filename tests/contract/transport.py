"""S02 rules, matched controls, inference and receipt integrity."""

import json
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.transport import encounters, trajectory, verify
from benchmarks.transport_analysis import decision, summarize
from benchmarks.transport_trace import trace
from engines.chemistry import world
from engines.chemistry.transport import SIDE, diffuse, reactions, transport


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid S02 input accepted")


assert diffuse(0, 1, False) == (0, 1)
assert diffuse(0, 1, True) == (1, 0)
assert diffuse(1, 1, True) == (1, 1)
assert diffuse(4, 1, False) == (3, 2)
assert diffuse(1, 4, True) == (2, 3)

# One hot trimer in an otherwise empty world.
state = world.apply(list(world.initial({"side": SIDE, "seed": 1, "stock": 0})), SIDE**2)
state[0].update(atoms=["A", "B", "C"], entity="trimer", heat=2)
atoms = world.inventory(state)
ledger = world.audit(state, atoms)
for op in ("heat", "move"):
    counts = Counter()
    after, events = transport(state, 1, 1, op, counts)
    assert len(events) == sum(counts.values()) == 1
    assert not events[0]["births"] and not events[0]["deaths"]
    assert after[0]["heat"] == (1 if op == "heat" else 2)
    assert after[0]["entity"] == ("trimer" if op == "heat" else None)
    assert world.audit(after, atoms) == ledger

counts = Counter()
for seed in range(100):
    baseline = list(world.update(state, SIDE, seed, 1))
    protected = list(reactions(state, seed, 1, True, counts))
    world.audit(world.apply(protected, SIDE**2), atoms)
    for a, b in zip(baseline, protected, strict=True):
        if b.get("veto"):
            assert a["key"][1] == "cleave" and b["key"][1] == "hop"
            assert b["writes"][1]["after"]["entity"] == "trimer"
            assert b["writes"][0]["after"]["heat"] == 2
        else:
            assert a == b
assert counts["vetoes"] and counts["cleave"]

counts = Counter()
products = []
encounters({0: "AB", SIDE - 1: "BC"}, [("AB", "BC", {"key": [1, "blocked"]})], counts, products, 1)
encounters(
    {0: "AB", SIDE * (SIDE - 1): "BC"},
    [("BC", "AB", {"key": [2, "bond"], "births": ["child"]})],
    counts,
    products,
    2,
)
encounters({0: "AB", 1: "AB"}, [("AB", "AB", {})], counts, products, 3)
assert counts["one"] == 3 and counts["distinct"] == counts["adjacent"] == counts["matched"] == 2
assert counts["compatible"] == counts["products"] == 1 and products == [("child", 2)]

assert decision([0] * 16)["p_upper"] == 1
assert not decision([1] * 6 + [0] * 10)["established"]
assert decision([1] * 7 + [0] * 9)["established"]
assert not decision([Fraction(1, 8)] * 7 + [0] * 9)["established"]
reject(decision, [1] * 15)


def planted(last):
    # Script the observation stream only. AB + CA and BC + AB each reach
    # level two, then ABCA + BCAB joins at tick nine.
    events = [
        world.event([0, "init", i], [], [(i, [k + str(i)], 0, None)], "init")
        for i, k in enumerate("ABCABCAB")
    ]
    flux = Counter()
    state = world.apply(events, 8)
    atoms = world.inventory(state)
    yield 0, {"events": events, "ledger": world.audit(state, atoms)}, flux
    for tick in range(1, last + 1):
        occupied = [c for c in state.values() if c["entity"]]
        empty = [c for c in state.values() if not c["entity"]]
        events = []
        cells = occupied + empty
        for j in range(0, 8, 2):
            a, b = cells[j : j + 2]
            if tick in (3, 6, 9) and a["entity"]:
                op = "bond"
                assert a["atoms"][-1][0] != b["atoms"][0][0]
                outputs = [
                    (j // 2, a["atoms"] + b["atoms"], a["heat"] + 1, None),
                    (4 + j // 2, [], b["heat"], None),
                ]
                flux["bond"] += 1
            else:
                op = "idle"
                sites = (j // 2, 4 + j // 2) if tick in (3, 6, 9) else (j, j + 1)
                outputs = [(i, c["atoms"], c["heat"], c["entity"]) for i, c in zip(sites, (a, b))]
            events.append(world.event([tick, op, j], [a, b], outputs, op))
        state = world.apply(events, 8)
        yield tick, {"events": events, "ledger": world.audit(state, atoms)}, flux


for end in (10, 11):
    with (
        patch("benchmarks.transport.layers", return_value=planted(end)),
        patch("benchmarks.transport.STEPS", end),
    ):
        sample = trajectory((1, "0000"))
    assert sample["products"] == sample["matched"] == 1
    assert sample["survived"] == sample["success"] == int(end == 11)
    assert sample["first"] == (11 if end == 11 else None)
    assert sample["censored"] == int(end == 10)

with patch("benchmarks.transport_trace.layers", return_value=planted(11)):
    witness = trace(sample)
assert witness["types"]["ABCABCAB"]["parts"] == ["ABCA", "BCAB"]
assert witness["first"] == 11

# The two controls must produce the exact S01 event chains on a prior seed.
receipts = ROOT / "benchmarks/receipts"
old = json.loads((receipts / "scaling-s01.json").read_bytes())["rows"]
for arm in ("0000", "0001"):
    r = trajectory((1101, arm))
    ref = next(v for v in old if v["key"] == [1101, 16, arm == "0001"])
    assert ref["head"] == r["head"]
    for k in ("depth", "novelty"):
        assert ref["readings"][-1][k] == r[k]

path = receipts / "transport-s02.json"
verify(path)
rows = json.loads(path.read_bytes())["rows"]
reject(summarize, rows[:-1])
reject(summarize, [rows[1], *rows[1:]])
for changes in (
    {"initial": "mismatch"},
    {"heat_moved": 1},
    {"success": 1, "first": None},
    {"adjacent": 385},
    {"final_bonds": 144},
):
    reject(summarize, [{**rows[0], **changes}, *rows[1:]])

# A response driven solely by D must cancel in every other contrast.
synthetic = []
for r in rows:
    success = int(r["key"][1][2])
    synthetic.append(
        dict(
            r,
            success=success,
            depth=2 + success,
            first=11 if success else None,
            survived=success,
            censored=0,
            products=success,
            compatible=success,
            matched=success,
            adjacent=success,
            distinct=success,
            one=success,
        )
    )
factors = summarize(synthetic)["factors"]
for name, item in factors.items():
    assert item["seed_differences"] == [float(name == "D")] * 16
    assert item["primary"]["established"] == (name == "D")
