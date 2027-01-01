"""Recompute the published points and exercise incomplete and mixed-host evidence."""

import json
import sys
from copy import deepcopy
from pathlib import Path

bench = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(bench))
import e13_verify
import sys27

reports = {
    name: json.loads((bench / "receipts" / f"{name}-m1-pro.json").read_bytes())
    for name in sys27.NAMES
}
sys27.verify(reports)


def reject(check):
    try:
        sys27.verify(check)
    except ValueError:
        return
    raise AssertionError("invalid SYS27 data accepted")


for name in sys27.NAMES:
    bad = deepcopy(reports[name])
    if name == "batch":
        bad["campaigns"]["external"]["trials"].pop()
    else:
        bad["points"].pop()
    reject({**reports, name: bad})
reject({**reports, "cadence": {**reports["cadence"], "cpu": "another CPU"}})
reject({**reports, "coupled": {**reports["coupled"], "status": "incomplete"}})
for key, value in (("growth_ns", -1), ("child_sha256", "0" * 64), ("live", 0)):
    bad = deepcopy(reports["growth"])
    bad["points"][0]["trials"][3][key] = value
    reject({**reports, "growth": bad})

# Check the CPU-only matrix independently of accelerator-only rows.
cpu = deepcopy(reports)
for name, r in cpu.items():
    r["accelerator"] = None
    if name not in ("batch", "uneven"):
        r["points"] = [p for p in r["points"] if p["backend"] == "cpu"]
    if "comparison" in r:
        r["comparison"] = []
sys27.verify(cpu)

linux = bench / "receipts/linux-x86_64"
recorded = json.loads((linux / "cost.json").read_bytes())
assert recorded == sys27.index(linux, "virtual")
assert recorded["accelerator"] is None
assert recorded["build"]["platform"] == "Linux" and recorded["build"]["processor"] == "x86_64"
pilot = json.loads((linux / "pilot.json").read_bytes())
assert pilot["backend"] == "cpu" and pilot["build"] == recorded["build"]
worker = json.loads((linux / "batch.json").read_bytes())["binaries"]["biosphere-life"]
assert pilot["worker_sha256"] == worker
e13_verify.verify(pilot, linux / "pilot.jsonl", "smoke")
for target in ("day", "mixed"):
    try:
        e13_verify.verify(pilot, linux / "pilot.jsonl", target)
    except ValueError:
        continue
    raise AssertionError("CPU pilot accepted for release endurance")
