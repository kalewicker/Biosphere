"""Exact checkpoint recovery and B06 receipt validation."""

import copy
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import cadence as b

binary = Path(sys.argv[1]) / "biosphere-life"


def reject(output, period=128, restore=True):
    try:
        b.invoke(binary, "cpu", period, output, restore)
    except subprocess.CalledProcessError as exc:
        assert exc.returncode > 0
    else:
        raise AssertionError("invalid request accepted")


with TemporaryDirectory() as folder:
    output = Path(folder) / "checkpoints"
    reject(output, 7, False)
    reject(output, 0)
    assert not output.exists()
    row = b.invoke(binary, "cpu", 128, output)
    assert len(row["pauses_ns"]) == 32
    assert b.audit(output, 128) > 0
    resumed = b.invoke(binary, "cpu", 128, output, True)
    _, frames, series = b.oracle()
    for result in (row, resumed):
        assert result["samples_sha256"] == series and result["final_sha256"] == frames[b.STOP]
    assert resumed["steps"] == 2048 and not resumed["pauses_ns"]
    reject(output, 128, False)
    reject(output, 8)
    path = output / "2048.manifest.json"
    raw = path.read_bytes()
    data = json.loads(raw)
    data["samples"][1] += 1
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n")
    reject(output)
    path.write_bytes(raw)
    path = output / "2048.life"
    path.write_bytes(path.read_bytes()[:-1])
    reject(output)
    path.unlink()
    reject(output)

report = json.loads((root / "benchmarks/receipts/cadence-m1-pro.json").read_bytes())
assert report["status"] == "complete" and report["accelerator"] == "metal"
assert len(b.verify(report)) == 6 and b.regressions(report, report) == []
changed = copy.deepcopy(report)
point = changed["points"][1]
for run in point["runs"][2:]:
    run["elapsed_ns"] *= 2
    run["wall_ns"] *= 2
point["summary"] = b.summarize(point, changed["points"][0]["runs"])
assert b.regressions(changed, report)[0][-2] == "ticks_s"
point["runs"][2]["pauses_ns"].pop()
try:
    b.verify(changed)
except ValueError:
    pass
else:
    raise AssertionError("missing checkpoint timing accepted")
