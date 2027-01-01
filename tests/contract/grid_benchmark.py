"""Check the native small points and analysis of paired trials."""

import copy
import json
import runpy
import subprocess
import sys
from pathlib import Path
from statistics import median

grids = runpy.run_path(str(Path(__file__).resolve().parents[2] / "benchmarks/grids.py"))
directory = Path(sys.argv[1]).resolve()
life = grids["run_point"](directory, "life", 127, "cpu")
field = grids["run_point"](directory, "field", 512, "cpu")
assert len(life["warmup"]) == 2 and len(life["cold"]["dispatch_ns"]) == 1
assert life["cold"]["live"] == 4512
assert len(life["trials"]) == 12
for i, row in enumerate(life["trials"]):
    assert row["live"] == 3499 and row["pair"] == i // 2
    assert row["preview_bytes"] == ((i + i // 2) % 2) * 127 * 131 * 8
    assert len(row["dispatch_ns"]) == 8 and 0 < sum(row["dispatch_ns"]) <= row["elapsed_ns"]
assert len(field["warmup"]) == 1 and len(field["trials"]) == 6
assert field["summary"]["peak_backend_bytes"] == 512**2 * 16
assert (
    abs(
        field["summary"]["effective_GB_s"]["median"]
        - median([512**2 * 8 * 16 / r["elapsed_ns"] for r in field["trials"]])
    )
    < 1e-10
)
for row in field["trials"]:
    assert 0 < row["rms"] <= row["max_abs"] < 2e-6 and row["max_fraction"] <= 1
for engine, backend, size in (
    ("life", "cpu", 512),
    ("field", "cpu", 127),
    ("life", "metal", 127),
    ("field", "metal", 512),
):
    worker = directory / ("biosphere-" + engine + (".exe" if sys.platform == "win32" else ""))
    assert (
        subprocess.run(
            [worker, "--benchmark", backend, str(size)], check=False, capture_output=True
        ).returncode
        != 0
    )

baseline = {
    "schema": "v1",
    "status": "complete",
    "cpu": "fixture",
    "machine": "arm64",
    "accelerator": None,
    "points": [life, field],
}
changed = copy.deepcopy(baseline)
assert grids["regressions"](changed, baseline) == []
for row in changed["points"][1]["trials"]:
    row["elapsed_ns"] *= 2
changed["points"][1]["summary"] = grids["summarize"](changed["points"][1])
assert grids["regressions"](changed, baseline) == [
    {"id": "B02", "width": 512, "backend": "cpu", "metric": "updates_s", "loss_pct": 50}
]
changed["cpu"] = "different"
try:
    grids["regressions"](changed, baseline)
except ValueError:
    pass
else:
    raise AssertionError("incompatible baseline accepted")

receipt = json.loads(
    (Path(__file__).resolve().parents[2] / "benchmarks/receipts/grids-m1-pro.json").read_text()
)
points = receipt["points"]
assert receipt["status"] == "complete"
assert [(p["id"], p["width"], p["backend"]) for p in points] == [
    (name, w, backend)
    for name, widths in (("B01", (127, 1024, 4096)), ("B02", (512, 2048, 4096)))
    for w in widths
    for backend in ("cpu", "metal")
]
assert grids["comparison"](points) == receipt["comparison"]
assert grids["regressions"](receipt, receipt) == []
for p in points:
    assert p["summary"] == grids["summarize"](p)
    sites = p["width"] * p["height"]
    for trial in [p["cold"], *p["warmup"], *p["trials"]]:
        assert trial["device"] == ("Apple M1 Pro" if p["backend"] == "metal" else "host CPU")
        assert 0 < trial["elapsed_ns"] < p["process_ns"]
        if p["id"] == "B01":
            assert len(trial["dispatch_ns"]) == (1 if trial is p["cold"] else 8)
            assert sum(trial["dispatch_ns"]) <= trial["elapsed_ns"]
        else:
            assert trial["max_fraction"] <= 1 and p["grid_buffer_bytes"] == 16 * sites
    if p["id"] == "B01":
        pairs = [p["trials"][i : i + 2] for i in range(0, 12, 2)]
        ratios = []
        for pair in pairs:
            off, on = sorted(pair, key=lambda r: r["preview_bytes"])
            assert off["preview_bytes"] == 0 and on["preview_bytes"] == 8 * sites
            assert off["live"] == on["live"]
            ratios.append(100 * (on["elapsed_ns"] / off["elapsed_ns"] - 1))
        assert median(ratios) == p["summary"]["preview_overhead_pct"]["median"]

for point, key, value in (
    (life, "preview_bytes", 1),
    (field, "max_fraction", 1.01),
    (field, "elapsed_ns", 0),
):
    invalid = copy.deepcopy(point)
    invalid["trials"][0][key] = value
    try:
        grids["summarize"](invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid raw measurement accepted")

for shape, pairs, wins in (("regular", 10000, 5000), ("skewed", 9900, 1900)):
    point = grids["run_point"](directory, shape, 10000, "cpu")
    assert point["summary"]["scratch_bytes_per_edge"] == 4
    assert point["summary"]["conflict_fraction"] == (pairs - wins) / pairs
    assert point["summary"]["committed_s"]["median"] == median(
        wins * 1e9 / r["elapsed_ns"] for r in point["trials"]
    )
    for key in ("candidates", "committed", "peak_payload_bytes", "dispatches"):
        invalid = copy.deepcopy(point)
        invalid["trials"][1][key] += 1
        try:
            grids["summarize"](invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid rewrite accounting accepted")

rewrites = json.loads(
    (Path(__file__).resolve().parents[2] / "benchmarks/receipts/rewrites-m1-pro.json").read_text()
)
points = rewrites["points"]
assert [(p["shape"], p["edges"], p["backend"]) for p in points] == [
    (shape, n, backend)
    for shape in ("regular", "skewed")
    for n in (10000, 100000, 1000000)
    for backend in ("cpu", "metal")
]
assert grids["comparison"](points) == rewrites["comparison"]
assert grids["regressions"](rewrites, rewrites) == []
for p in points:
    assert p["summary"] == grids["summarize"](p)
    assert p["cold"]["device"] == ("Apple M1 Pro" if p["backend"] == "metal" else "host CPU")
    assert sum(t["elapsed_ns"] for t in p["trials"]) < p["process_ns"]

receipts = Path(__file__).resolve().parents[2] / "benchmarks/receipts"
workers = set()
for mode, count in (("serial", 1), ("four", 4)):
    report = json.loads((receipts / f"rewrites-{mode}-m1-pro.json").read_text())
    assert report["status"] == "complete"
    assert [(p["shape"], p["edges"]) for p in report["points"]] == [
        (p["shape"], p["edges"]) for p in points if p["backend"] == "cpu"
    ]
    for p in report["points"]:
        assert p["cpu_threads"] == count and p["summary"] == grids["summarize"](p)
        workers.add(p["worker_sha256"])
    if count == 1:
        serial = report
assert len(workers) == 1
try:
    grids["regressions"](report, serial)
except ValueError:
    pass
else:
    raise AssertionError("mixed thread counts accepted")

live = grids["run_point"](directory, "skewed", 10000, "cpu", 4)
assert live["cpu_threads"] == 4
live["trials"][0]["cpu_threads"] = 1
try:
    grids["summarize"](live)
except ValueError:
    pass
else:
    raise AssertionError("mismatched trial accepted")

current = json.loads((receipts / "rewrites-regression-m1-pro.json").read_text())
assert grids["regressions"](current, rewrites) == current["investigate"] == []
