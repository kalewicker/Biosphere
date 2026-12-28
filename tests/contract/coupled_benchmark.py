"""Replay the B07 receipt checks and exercise headless / dummy SDL on the local build."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import coupled as b


def run(mode):
    return json.loads(
        subprocess.check_output(
            [sys.argv[1], "cpu", mode], env={**os.environ, "SDL_VIDEODRIVER": "dummy"}
        )
    )


headless = run("headless")
assert headless["initial"] == 8192 and len(headless["rows"]) == 180
assert all(r[1] == 0 for r in headless["rows"])
if "sdl" in sys.argv[2:]:
    viewer = run("software")
    assert viewer["renderer"] == "software" and all(r[1] > 0 for r in viewer["rows"])
    assert headless["trajectory"] == viewer["trajectory"]
    assert [r[2:] for r in headless["rows"]] == [r[2:] for r in viewer["rows"]]

else:
    refused = subprocess.run([sys.argv[1], "cpu", "viewer"], capture_output=True, check=False)
    assert refused.returncode == 1 and b"SDL2" in refused.stderr

report = json.loads((root / "benchmarks/receipts/coupled-m1-pro.json").read_bytes())
b.verify(report)
assert report["accelerator"] == "metal" and b.compare(report, report) == []
for error in ("missing", "trajectory", "credit", "drift"):
    bad = copy.deepcopy(report)
    point = bad["points"][0]
    run_data = point["viewer"][3]
    if error == "missing":
        run_data["frame_ns"].pop()
    elif error == "trajectory":
        run_data["trajectory"] = "0" * 64
    elif error == "credit":
        point["ledger"][2][3] += 1
    else:
        point["ledger"][2][-1] = 0.11
    try:
        b.verify(bad)
    except ValueError:
        continue
    raise AssertionError(error)


slower = copy.deepcopy(report)
point = slower["points"][0]
for row in point["headless"][2:]:
    row["elapsed_ns"] *= 2
    row["wall_ns"] *= 2
point["summary"] = b.summarize(point)
assert b.compare(slower, report) == [["cpu", "headless", "ns_per_exchange"]]
