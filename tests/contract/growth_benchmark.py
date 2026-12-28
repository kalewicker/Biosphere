"""Recompute all B04 summaries and exercise both CLI recovery paths."""

import copy
import json
import sys
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import growth

report = json.loads((root / "benchmarks/receipts/growth-m1-pro.json").read_text())
assert report["status"] == "complete" and report["schema"] == "biosphere.growth.v1"
assert [(p["kind"], p["cap"], p["backend"]) for p in report["points"]] == [
    (kind, cap, backend)
    for kind in ("doubling", "recursive")
    for cap in (20, 300, 2048)
    for backend in (("cpu", "metal") if kind == "doubling" else ("cpu",))
]
parents = {}
for p in report["points"]:
    recursive = p["kind"] == "recursive"
    forecast = p["forecast"]
    count = 3 if recursive else 1
    generation = 0
    while True:
        after = 2 * count - int(recursive)
        if after > p["cap"]:
            break
        count = after
        generation += 1
    assert after == p["child_cap"] and generation == forecast["generation"]
    assert forecast["stop_reason"] == ("node_cap" if recursive else "edge_capacity")
    assert forecast["nodes" if recursive else "edges"] == count
    assert forecast["peak_live_bytes"] == count * (32 if recursive else 48)
    assert forecast["checkpoint_bytes"] == (
        32 + 40 * (2**generation) if recursive else 28 + 16 * count
    )
    assert p["device"] == ("host CPU" if p["backend"] == "cpu" else "Apple M1 Pro")
    assert len(p["trials"]) == 6
    for row in [p["cold"], p["warmup"], *p["trials"]]:
        assert row["live"] == count and row["child_sha256"] == p["uninterrupted_sha256"]
        assert row["peak_live_bytes"] == forecast["peak_live_bytes"]
        assert row["checkpoint_bytes"] == forecast["checkpoint_bytes"]
        pair = row["parent_sha256"], row["child_sha256"]
        assert parents.setdefault((p["kind"], p["cap"]), pair) == pair
    for metric in growth.METRICS:
        values = [row[metric] for row in p["trials"]]
        assert min(values) > 0
        assert p["summary"][metric] == {
            "median": median(values),
            "minimum": min(values),
            "maximum": max(values),
        }

for name in ("doubling", "recursive"):
    point = growth.point(Path(sys.argv[1]).resolve(), name, "cpu", 20)
    assert (point["cold"]["parent_sha256"], point["uninterrupted_sha256"]) == parents[name, 20]

assert growth.regressions(report, report) == []
slow = copy.deepcopy(report)
slow["points"][0]["summary"]["recovery_ns"]["median"] *= 1.25
(loss,) = growth.regressions(slow, report)
assert loss["metric"] == "recovery_ns" and loss["increase_pct"] == 25
