"""Exercise the production queue, then check every B05 dispatch interval."""

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import batch

directory = Path(sys.argv[1]).resolve()
cli = directory / "biosphere"


def invoke(*args, code=0):
    proc = subprocess.run([cli, *map(str, args)], capture_output=True, check=False, timeout=30)
    assert proc.returncode == code, (proc.stderr, args)
    return proc.stdout


def plan(doc, *extra, code=0):
    recipe.write_text(json.dumps(doc))
    output = invoke("plan", recipe, *extra, code=code)
    if code == 0:
        return json.loads(output)


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    recipe = folder / "source.json"
    for mode in batch.PROFILES:
        doc = batch.recipe(cli, mode, 3)
        scheduled = plan(doc)
        assert [(job["treatment"], job["seed"]) for job in scheduled["jobs"]] == [
            (name, i) for i in (1, 2, 3) for name in batch.ARMS
        ]
        original = copy.deepcopy(doc)
        del original["execution"]["queue_order"]
        grouped = plan(original)
        assert [(job["treatment"], job["seed"]) for job in grouped["jobs"]] == [
            (name, i) for name in batch.ARMS for i in (1, 2, 3)
        ]
        assert grouped["study_sha256"] != scheduled["study_sha256"]
        invalid = copy.deepcopy(doc)
        invalid["execution"]["queue_order"] = "unknown"
        plan(invalid, code=2)
        sample = batch.run(directory, mode, doc, folder / mode)
        assert sample["metrics"]["max_dispatch_imbalance"] == 1
        campaign = folder / mode / "campaign"
        invoke("reindex", campaign)
        assert batch.audit(campaign, sample["wall_ns"], 3)["rows"] == sample["rows"]
        logical = json.loads(invoke("journal", campaign, "--logical"))
        assert "dispatch_ns" not in json.dumps(logical)
        raw = json.loads(invoke("journal", campaign))
        assert len(raw["entries"]) == 6
        for entry, row in zip(raw["entries"], sample["rows"], strict=True):
            q = entry["outcome"]["queue"]
            assert [q["dispatch_ns"], q["service_ns"]] == row[1:]

        # Recreate a queue with an untouched suffix. A second invocation owns
        # a new clock origin and must preserve every earlier service interval.
        last = raw["jobs"][-1]["run_id"]
        (campaign / "runs" / last).rename(folder / (mode + "-held"))
        options = ["--engine", directory / "batch-life"] if mode == "external" else []
        invoke("resume", campaign, *options)
        resumed = json.loads(invoke("journal", campaign))["entries"]
        assert resumed[:-1] == raw["entries"][:-1]
        tail = resumed[-1]["outcome"]
        assert tail["queue"]["session"] == tail["attempt_id"]
        assert tail["queue"]["session"] != resumed[0]["outcome"]["queue"]["session"]
        try:
            batch.audit(campaign, sample["wall_ns"], 3)
        except ValueError as error:
            assert "multiple dispatch sessions" in str(error)
        else:
            raise AssertionError("mixed dispatch sessions accepted")

    doc = batch.recipe(cli, "external", 2)
    plan(doc, "--set", '/model/parameters/boundary="periodic"', code=2)
    for pointer, value in (
        ("/model/engine", "other"),
        ("/model/parameters/unknown", True),
        ("/model/parameters/boundary", 3),
        ("/model/parameters/cells", []),
    ):
        bad = copy.deepcopy(doc)
        bad["treatments"][0]["set"] = {pointer: value}
        plan(bad, code=2)
    doc["model"]["adapter_level"] = 2
    plan(doc, code=2)
    # A retry consumes the next attempt ordinal without advancing the arm.
    crash = batch.recipe(cli, "external", 2)
    crash["model"]["parameters"] = {"fault": "none", "fault_seed": 1}
    crash["treatments"] = [
        {"id": "first", "set": {"/model/parameters/fault": "kill_first"}},
        {"id": "second", "set": {}},
    ]
    crash["execution"]["max_attempts"] = 2
    planned = plan(crash)
    campaign = folder / "retry"
    invoke("run", recipe, campaign, "--engine", directory / "seed-square")
    result = json.loads((campaign / "reports/summary.json").read_bytes())
    assert result["completed"] == 4 and result["retried"] == 1
    jobs = planned["jobs"]
    assert [(a["run_id"], a["ordinal"], a["selected"]) for a in result["attempts"]] == [
        (jobs[0]["run_id"], 1, False),
        (jobs[0]["run_id"], 2, True),
        *((job["run_id"], 1, True) for job in jobs[1:]),
    ]
    assert result["attempts"][0]["reason"] == "worker_signal"
    native = batch.recipe(cli, "native")
    assert len(plan(native)["jobs"]) == 1000
    plan(batch.recipe(cli, "native", 501), code=2)
    native["execution"]["stop"]["at"] = 16
    native["analysis"]["endpoints"][0]["at"] = 16
    plan(native, code=2)

report = json.loads((root / "benchmarks/receipts/batch-m1-pro.json").read_bytes())
assert report["status"] == "complete" and report["schema"] == "biosphere.batch.v1"
assert report["order"] == [["external", "native"], ["native", "external"]] * 4
assert report["counts"] == batch.EXPECTED == {"torus": [5] * 13, "wall": [5, 4, 3] + [4] * 10}
for mode in batch.PROFILES:
    doc = batch.recipe(cli, mode)
    assert (
        report["recipes"][mode]
        == hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    )
    entry = report["campaigns"][mode]
    assert entry["summary"] == batch.summary(entry["trials"])
    for t in [entry["cold"], entry["warmup"], *entry["trials"]]:
        rows = t["rows"]
        assert t["files"] >= 1000 and t["output_bytes"] > 0
        assert [row[0] for row in rows] == [v for i in range(1, 501) for v in (i, -i)]
        assert t["metrics"] == batch.metrics(rows, t["wall_ns"], 500)
        service = sum(r[2] for r in rows)
        assert t["metrics"]["scheduling_ns"] == sum(rows[-1][1:]) - service
        assert t["metrics"]["completed_per_arm"] == [500, 500]
    assert entry["summary"]["trials_min"]["median"] == median(
        60e12 / t["wall_ns"] for t in entry["trials"]
    )

for rows in ([], [[1, 0, 1], [-1, 0, 2]], [[-1, 0, 1], [1, 2, 2]], [[1, 0, 1], [-1, 2, 10]]):
    try:
        batch.metrics(rows, 10, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid measured queue accepted")
assert batch.regressions(report, report) == []
slow = copy.deepcopy(report)
external = slow["campaigns"]["external"]
for trial in external["trials"]:
    trial["wall_ns"] *= 2
    trial["metrics"] = batch.metrics(trial["rows"], trial["wall_ns"], 500)
external["summary"] = batch.summary(external["trials"])
assert batch.regressions(slow, report) == [{"profile": "external", "loss_pct": 50}]

assert json.loads(batch.encode(report)) == report
for change in ("missing", "clock", "total"):
    bad = copy.deepcopy(report)
    entry = bad["campaigns"]["external"]
    if change == "missing":
        entry["warmup"]["rows"].pop()
    elif change == "clock":
        entry["cold"]["rows"][0][1] = -1
    else:
        entry["summary"]["trials_min"]["median"] *= 2
    try:
        batch.regressions(report, bad)
    except ValueError:
        pass
    else:
        raise AssertionError("inconsistent baseline accepted")
