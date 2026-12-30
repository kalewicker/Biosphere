"""Recompute REN09 from raw timings, retaining dropped frames and missing feedback."""

import json
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

bench = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(bench))
from preview import p95, verify

data = json.loads((bench / "receipts/preview-m1-pro.json").read_bytes())
assert data["source_sha256"] == sha256((bench / "preview.cpp").read_bytes()).hexdigest()
assert verify(data) and data["met_target"]
assert p95([1] * 18, 2) is None
assert p95([1] * 19, 1) == 1e-6
for change in ("skip", "time", "throughput", "digest"):
    copy = deepcopy(data)
    row = copy["rows"][1]
    if change == "skip":
        row["producer_skips"] += 1
    elif change == "time":
        row["input_ns"][1][1] = 0
    elif change == "throughput":
        row["summary"]["solver_updates_s"] *= 2
    else:
        row["state_sha256"] = "0" * 64
    try:
        verify(copy)
    except ValueError:
        continue
    raise AssertionError(change)
