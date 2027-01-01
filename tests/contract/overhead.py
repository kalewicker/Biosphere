"""Run both CPU comparisons and independently recheck the archived timing matrix."""

import json
import sys
from copy import deepcopy
from pathlib import Path

bench = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(bench))
import field_compare
import overhead

directory = Path(sys.argv[1]).resolve()
for engine in overhead.WIDTH:
    doc = overhead.recipe(directory, engine, "cpu", True)
    overhead.pair(directory, engine, "cpu", doc, False, True)

report = json.loads((bench / "receipts/overhead-m1-pro.json").read_bytes())
overhead.verify(report)
for point in report["points"]:
    assert point["recipe"] == overhead.recipe(directory, point["engine"], point["backend"], False)
for case in ("missing", "partial", "order", "endpoint", "backend", "timing", "threshold", "steps"):
    bad = deepcopy(report)
    point = bad["points"][0]
    row = point["trials"][0]
    if case == "missing":
        bad["points"].pop()
    elif case == "partial":
        point["trials"].pop()
    elif case == "order":
        row["order"].reverse()
    elif case == "endpoint":
        row["outputs"]["wall"]["sha256"] = "0" * 64
    elif case == "backend":
        row["loops"][0]["backend"] = "metal"
    elif case == "timing":
        row["loops"][0]["kernel_ns"] = 0
    elif case == "steps":
        point["recipe"]["execution"]["stop"]["at"] -= 1
    else:
        point["summary"]["below_5_pct"] = not point["summary"]["below_5_pct"]
    try:
        overhead.verify(bad)
    except ValueError:
        continue
    raise AssertionError(case)

comparison = json.loads((bench / "receipts/field-compare-m1-pro.json").read_bytes())
assert comparison["schema"] == field_compare.SCHEMA and comparison["status"] == "complete"
assert [point["backend"] for point in comparison["points"]] == ["cpu", "metal"]
previous = {p["backend"]: p["cold"]["outputs"] for p in report["points"] if p["engine"] == "field"}
for point in comparison["points"]:
    assert point["pairs"][0]["baseline"]["outputs"] == previous[point["backend"]]
    assert point["recipe"] == overhead.recipe(directory, "field", point["backend"], False)
    assert point["summary"] == field_compare.summarize(point)
    assert point["workers"]["baseline"] != point["workers"]["candidate"]
    for case in ("truncated", "order", "changed"):
        bad = deepcopy(point)
        if case == "truncated":
            bad["pairs"].pop()
        elif case == "order":
            bad["pairs"][4]["order"].reverse()
        else:
            # Internally consistent endpoint that differs from the other arm.
            run = bad["pairs"][2]["candidate"]
            run["loops"][0]["sha256"] = run["outputs"]["periodic"]["sha256"] = "1" * 64
        try:
            field_compare.summarize(bad)
        except ValueError:
            continue
        raise AssertionError(case)

for name, extended in (
    ("overhead-linux-epyc7763", False),
    ("long-life-m1-pro", True),
    ("long-field-m1-pro", True),
):
    data = json.loads((bench / "receipts" / (name + ".json")).read_bytes())
    overhead.verify(data)
    for point in data["points"]:
        assert point["recipe"] == overhead.recipe(
            directory, point["engine"], point["backend"], False, extended
        )
    if extended:
        assert data["schema"] == (
            overhead.LONG_FIELD if name.startswith("long-field") else overhead.LONG
        )
        assert [p["backend"] for p in data["points"]] == ["cpu", "metal"]
        bad = deepcopy(data)
        bad["points"][0]["trials"][0]["loops"][0]["steps"] = 256
        try:
            overhead.verify(bad)
        except ValueError:
            continue
        raise AssertionError("short loop accepted for long campaign")
