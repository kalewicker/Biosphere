"""Check native uneven workloads and reject altered B08 measurements."""

import copy
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import uneven as b

for model in b.MODELS:
    row = b.measure(Path(sys.argv[1]), model, "striped")
    b.validate(row, model, "striped")

report = json.loads((root / "benchmarks/receipts/uneven-m1-pro.json").read_bytes())
assert report["status"] == "complete" and b.regressions(report, report) == []
repeat = json.loads((root / "benchmarks/receipts/uneven-repeat-m1-pro.json").read_bytes())
assert (
    repeat["status"] == "complete" and b.regressions(repeat, report) == repeat["investigate"] == []
)
assert (
    repeat["baseline_sha256"]
    == hashlib.sha256((root / "benchmarks/receipts/uneven-m1-pro.json").read_bytes()).hexdigest()
)
for key in ("work", "sequence", "correct", "delay_bytes", "worker_ns"):
    corrupted = copy.deepcopy(report)
    row = corrupted["points"][4]["runs"][1]
    row[key] = 0 if key not in ("worker_ns", "work") else [1]
    try:
        b.verify(corrupted)
    except ValueError:
        continue
    raise AssertionError(key)
changed = copy.deepcopy(report)
point = changed["points"][2]
for run in point["runs"][2:]:
    run["elapsed_ns"] *= 2
    run["wall_ns"] *= 2
point["summary"] = b.summarize(point, changed["points"][0]["runs"])
assert b.regressions(changed, report) == [["vm", "striped"]]
