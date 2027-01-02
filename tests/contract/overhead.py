"""Run both CPU comparisons and independently recheck the archived timing matrix."""

import json
import sys
from copy import deepcopy
from pathlib import Path

bench = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(bench))
import field_compare
import overhead
import reindex_compare
import startup
import threaded_grids

directory = Path(sys.argv[1]).resolve()
for engine in overhead.WIDTH:
    doc = overhead.recipe(directory, engine, "cpu", True)
    overhead.pair(directory, engine, "cpu", doc, False, True)

report = json.loads((bench / "receipts/overhead-m1-pro.json").read_bytes())
overhead.verify(report)
threaded = json.loads((bench / "receipts/threaded-grids-m1-pro.json").read_bytes())
previous = json.loads((bench / "receipts/threaded-grids-barrier-m1-pro.json").read_bytes())
assert previous["status"] == "complete" and previous["schema"] == threaded["schema"]
for old, new in zip(previous["points"], threaded["points"], strict=True):
    assert threaded_grids.summarize(old) == old["summary"]
    assert old["recipe"] == new["recipe"]
    assert old["pairs"][0][0]["outputs"] == new["pairs"][0][0]["outputs"]
assert threaded["status"] == "complete" and threaded["schema"] == "biosphere.threaded-grids.v1"
assert [point["engine"] for point in threaded["points"]] == ["life", "field"]
for point in threaded["points"]:
    assert threaded_grids.summarize(point) == point["summary"]
    old = next(
        p for p in report["points"] if p["backend"] == "cpu" and p["engine"] == point["engine"]
    )
    assert old["recipe"] == point["recipe"]
    for name, row in point["pairs"][0][0]["outputs"].items():
        assert row["final"] == old["cold"]["outputs"][name]["sha256"]
    for case in ("lane", "trajectory", "partial"):
        bad = deepcopy(point)
        if case == "lane":
            bad["pairs"][2][0]["threads"] = 4
        elif case == "trajectory":
            bad["pairs"][-1][1]["outputs"][name]["trajectory"] = "0" * 64
        else:
            bad["pairs"].pop()
        try:
            threaded_grids.summarize(bad)
        except ValueError:
            continue
        raise AssertionError(case)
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

doc = overhead.recipe(directory, "field", "cpu", True)
ordinary = overhead.pair(directory, "field", "cpu", doc, False, True)
timed = overhead.pair(directory, "field", "cpu", doc, True, True, timing=True)
assert "phases" not in ordinary and ordinary["outputs"] == timed["outputs"]
assert sum(timed["phases"].values()) == timed["campaign_ns"]
original = json.loads((bench / "receipts/long-field-m1-pro.json").read_bytes())
for name in (
    "field-timing-m1-pro",
    "long-field-segments-m1-pro",
    "long-field-rebuild-m1-pro",
    "long-field-overlap-m1-pro",
    "long-field-words-m1-pro",
    "long-field-checked-m1-pro",
    "long-field-prepared-m1-pro",
):
    data = json.loads((bench / "receipts" / (name + ".json")).read_bytes())
    overhead.verify(data)
    assert len(data["points"]) == len(original["points"])
    for old, new in zip(original["points"], data["points"]):
        assert old["recipe"] == new["recipe"]
        assert old["cold"]["outputs"] == new["cold"]["outputs"]
    if name.startswith("field-timing"):
        assert data["schema"] == overhead.FIELD_TIMING
        for case in ("missing", "negative", "sum", "profile"):
            bad = deepcopy(data)
            phases = bad["points"][0]["trials"][0]["phases"]
            if case == "missing":
                phases.pop("pressure_ns")
            elif case == "negative":
                phases["advance_ns"] += phases["observe_ns"] + 1
                phases["observe_ns"] = -1
            elif case == "sum":
                phases["advance_ns"] += 1
            else:
                bad["schema"] = overhead.LONG_FIELD
            try:
                overhead.verify(bad)
            except ValueError:
                continue
            raise AssertionError(case)

rebuild = json.loads((bench / "receipts/reindex-field-m1-pro.json").read_bytes())
assert rebuild["status"] == "complete" and rebuild["schema"] == "biosphere.reindex-compare.v1"
assert rebuild["recipe"] == original["points"][0]["recipe"]
assert rebuild["summary"] == reindex_compare.summarize(rebuild)
for case in ("order", "partial", "different"):
    bad = deepcopy(rebuild)
    if case == "order":
        bad["pairs"][2]["order"].reverse()
    elif case == "partial":
        bad["pairs"].pop()
    else:
        bad["pairs"][0]["candidate"]["sha256"] = "0" * 64
    try:
        reindex_compare.summarize(bad)
    except ValueError:
        continue
    raise AssertionError(case)

for name in ("reindex-poll-m1-pro", "reindex-pipe-m1-pro"):
    row = json.loads((bench / "receipts" / (name + ".json")).read_bytes())
    assert row["status"] == "complete" and row["recipe"] == rebuild["recipe"]
    assert row["summary"] == reindex_compare.summarize(row)
    if name == "reindex-poll-m1-pro":
        assert row["schema"] == "biosphere.reindex-compare.v1"
        binaries = row["binaries"]
    else:
        assert row["schema"] == "biosphere.reindex-compare.v2" and row["binaries"] == binaries
        for case in ("timing", "missing", "different"):
            bad = deepcopy(row)
            if case == "timing":
                bad["wait"] = "poll"
            elif case == "missing":
                bad["pairs"][0]["baseline"].pop("catalog_sha256")
            else:
                bad["pairs"][-1]["candidate"]["catalog_sha256"] = "0" * 64
            try:
                reindex_compare.summarize(bad)
            except ValueError:
                continue
            raise AssertionError(case)

for mode in ("split", "overlap"):
    row = json.loads((bench / "receipts" / f"reindex-{mode}-m1-pro.json").read_bytes())
    assert row["status"] == "complete" and row["schema"] == "biosphere.reindex-compare.v2"
    assert row["recipe"] == rebuild["recipe"]
    assert row["summary"] == reindex_compare.summarize(row)
    assert row["binaries"]["baseline"] != row["binaries"]["candidate"]
    if mode == "split":
        split = row["binaries"]
    else:
        assert split["baseline"] == row["binaries"]["baseline"]
        assert split["candidate"] != row["binaries"]["candidate"]

validation = json.loads((bench / "receipts/field-validation-m1-pro.json").read_bytes())
assert validation["schema"] == field_compare.VALIDATION and validation["status"] == "complete"
assert [p["backend"] for p in validation["points"]] == ["cpu", "metal"]
for point, old in zip(validation["points"], original["points"], strict=True):
    assert point["recipe"] == old["recipe"]
    assert point["pairs"][0]["baseline"]["outputs"] == old["cold"]["outputs"]
    assert point["summary"] == field_compare.summarize(point, timing=True)
    for case in ("identical", "zero", "unbalanced", "missing", "short"):
        bad = deepcopy(point)
        run = bad["pairs"][4]["candidate"]
        phases = run["phases"]
        if case == "identical":
            bad["workers"]["candidate"] = bad["workers"]["baseline"]
        elif case == "zero":
            phases["advance_ns"] += phases["validate_ns"]
            phases["validate_ns"] = 0
        elif case == "unbalanced":
            phases["validate_ns"] += 1
        elif case == "missing":
            del run["phases"]
        else:
            run["loops"][0]["steps"] = 256
        try:
            field_compare.summarize(bad, timing=True)
        except ValueError:
            continue
        raise AssertionError(case)

device = json.loads((bench / "receipts/metal-checked-m1-pro.json").read_bytes())
assert device["schema"] == field_compare.DEVICE and device["status"] == "complete"
(point,) = device["points"]
assert point["recipe"] == original["points"][1]["recipe"]
assert point["pairs"][0]["baseline"]["outputs"] == original["points"][1]["cold"]["outputs"]
assert point["summary"] == field_compare.device_summary(point)
# Moving time from the host check into the kernel cannot improve combined time.
shifted = deepcopy(point)
for row in shifted["pairs"]:
    phases = row["candidate"]["phases"]
    phases["advance_ns"] += phases["validate_ns"] - 1
    phases["validate_ns"] = 1
assert (
    field_compare.device_summary(shifted)["checked_step_change_pct"]
    == point["summary"]["checked_step_change_pct"]
)

launch = json.loads((bench / "receipts/startup-m1-pro.json").read_bytes())
assert launch["schema"] == startup.SCHEMA and launch["status"] == "complete"
assert len(set(launch["cli_sha256"].values())) == 2
assert launch["cli_sha256"]["candidate"] == device["cli_sha256"]
assert [p["backend"] for p in launch["points"]] == ["cpu", "metal"]
assert launch["points"][1]["worker_sha256"] == point["workers"]["baseline"]
for case in launch["points"]:
    assert case["recipe"] == overhead.recipe(directory, "field", case["backend"], True)
    assert case["summary"] == startup.summarize(case)
    for key in ("plan_ns", "run_ns", "placement", "final", "device"):
        bad = deepcopy(case)
        bad["pairs"][-1]["candidate"][key] = 0
        try:
            startup.summarize(bad)
        except ValueError:
            continue
        raise AssertionError(key)

prepared = json.loads((bench / "receipts/prepared-startup-m1-pro.json").read_bytes())
rebuilt = json.loads((bench / "receipts/reindex-prepared-m1-pro.json").read_bytes())
assert prepared["schema"] == startup.SCHEMA and prepared["status"] == "complete"
assert rebuilt["schema"] == "biosphere.reindex-compare.v2" and rebuilt["status"] == "complete"
assert rebuilt["recipe"] == rebuild["recipe"]
assert rebuilt["summary"] == reindex_compare.summarize(rebuilt)
assert prepared["cli_sha256"] == rebuilt["binaries"]
assert prepared["cli_sha256"]["baseline"] == launch["cli_sha256"]["candidate"]
for point, old in zip(prepared["points"], launch["points"], strict=True):
    assert point["prepared"] is True and point["recipe"] == old["recipe"]
    assert point["backend"] == old["backend"]
    assert startup.summarize(point) == point["summary"]
    bad = deepcopy(point)
    del bad["pairs"][3]["candidate"]["handoff"]
    try:
        startup.summarize(bad)
    except ValueError:
        continue
    raise AssertionError("missing handoff evidence")
