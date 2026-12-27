"""P9 benchmark, sham integrity, negative gates and campaign evidence."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engines.assembler.world import FAULTS, checkpoint, fork, start
from runtime.autopsy import BRANCH, SCREEN, diagnose, plateau, summary
from runtime.autopsy_panel import patient
from runtime.plan import digest

CLI = Path(sys.argv[1]).resolve()


def run(*args, code=0):
    result = subprocess.run(
        [CLI, "project", *map(str, args)], check=False, capture_output=True, text=True, timeout=90
    )
    assert result.returncode == code, (result.stderr, result.stdout[-1200:])
    if code == 0:
        return json.loads(result.stdout)


healthy = diagnose(patient("intact"))
assert healthy["gate"]["status"] == "growing" and not healthy["stages"]

for world in FAULTS:
    state = checkpoint(world, 101, BRANCH)
    original = start(world, 101)
    fork(state, ("protection", "capacity"))
    assert fork(state) == original
    assert fork(state, ("diversity",))[0][: BRANCH + 1] == original[0][: BRANCH + 1]

assert diagnose(lambda *_: ("resource_stop", []))["gate"]["status"] == "stopped"
assert diagnose(lambda *_: ("horizon", []))["gate"]["status"] == "instrument_failure"
rows = [{"levels": [1, 2, 2, 2], "stop": "horizon", "instrument": True} for _ in SCREEN]
assert plateau(rows)["status"] == "growing"
rows[0]["levels"][0] = 2
assert plateau(rows)["status"] == "plateau"
assert not summary([{"gains": [2, 0]}] * 6)["passes"]
assert not summary([{"gains": [4, 4]}] * 3 + [{"gains": [0, 0]}] * 3)["passes"]
assert summary([{"gains": [2, 2]}] * 4 + [{"gains": [0, 0]}] * 2)["passes"]

# An opaque interaction only responds to a pair. Every single fails.
baseline = start("types", 101)[0]
improved = fork(checkpoint("types", 101, BRANCH), ("diversity",))[0]


def interaction(seed, actions, timing):
    return "horizon", improved if set(actions) == {"capacity", "throughput"} else baseline


pair = diagnose(interaction)
assert pair["diagnosis"] == "capacity+throughput"
assert set(pair["parents"]) == set(SCREEN) | set(range(301, 307))


# A screen-only gain cannot survive confirmation, even as part of a pair.
def overfit(seed, actions, timing):
    return "horizon", improved if seed in SCREEN and "capacity" in actions else baseline


rejected = diagnose(overfit)
assert rejected["diagnosis"] == "unexplained"
assert all(not stage["confirmation"]["passes"] for stage in rejected["stages"])
try:
    diagnose(lambda seed, actions, timing: ("horizon", improved if timing == "fork" else baseline))
except ValueError as e:
    assert "sham diverged" in str(e)
else:
    raise AssertionError("sham mismatch accepted")

with TemporaryDirectory() as tmp:
    root = Path(tmp) / "campaign"
    export = Path(tmp) / "panel.json"
    summary_report = run("autopsy", "--export", export)
    report = json.loads(export.read_bytes())
    assert summary_report["passed"] and report["passed"]
    assert summary_report["digest"] == report.pop("digest") == digest(report)
    assert summary_report["diagnoses"] == {
        "population": "capacity",
        "types": "diversity",
        "scheduler": "throughput",
        "decay": "protection",
        "timer": "unexplained",
    }
    run("autopsy", "--export", export, code=2)
    for world, case in report["cases"].items():
        assert case["gate"]["status"] == "plateau"
        assert all(p["history"] == p["sham"] for p in case["parents"].values())
        for stage in case["stages"]:
            decisions = stage["decisions"]
            assert sum(d["method"] == "random" for d in decisions) == 2
            assert sum(d["method"] == "information" for d in decisions) == 6
            assert len({(d["seed"], tuple(d["actions"])) for d in decisions}) == len(decisions)
            assert all(d["seed"] in SCREEN for d in decisions)
        if world == "timer":
            assert [len(s["summaries"]) for s in case["stages"]] == [4, 6]
            assert all(not s["chosen"] for s in case["stages"])
        else:
            confirm = case["stages"][0]["confirmation"]
            assert confirm["passes"] and [d["seed"] for d in confirm["rows"]] == list(
                range(201, 207)
            )
    run("submit", root, ROOT / "examples/autopsy.json")
    task = run("run", root)["tasks"]["plateau/diagnose"]
    assert task["state"] == "completed"
    result = root / "attempts" / task["attempts"][0]["id"] / "result/report.json"
    assert result.read_bytes() == export.read_bytes()
