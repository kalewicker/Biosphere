"""SYS04–06. Compile, relocate, recover and execute through both public clients."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
CLI, ENGINE = (Path(p).resolve() for p in sys.argv[1:])
SEEDS = "/replication/seeds"
WIDTH = "/model/parameters/width"
EDITS = {SEEDS: [17, 19, 23], WIDTH: 13}
ARGS = ["--set", SEEDS + "=[17,19,23]", "--set", WIDTH + "=13"]


def call(*args, fail=False):
    p = subprocess.run([CLI, *args], text=True, capture_output=True, timeout=30, check=False)
    assert p.returncode == (2 if fail else 0), (args, p.stderr[:500])
    return p.stderr if fail else p.stdout


def read(path):
    return json.loads(path.read_bytes())


if not __debug__:
    raise RuntimeError("run with assertions enabled")

with TemporaryDirectory() as folder:
    base = Path(folder)
    source = base / "source.yaml"
    original = (ROOT / "examples/life.yaml").read_text()
    source.write_text(original)
    assert "6 jobs" in call("validate", source, *ARGS)
    plan = json.loads(call("plan", source, "--dry-run", *ARGS))
    jobs = plan["jobs"]
    assert len(jobs) == len({j["run_id"] for j in jobs}) == 6
    assert [(j["treatment"], j["seed"]) for j in jobs] == [
        (t, seed) for t in ("torus", "wall") for seed in EDITS[SEEDS]
    ]
    assert plan["overrides"] == EDITS
    moved = source.rename(base / "new path.yaml")
    assert json.loads(call("plan", moved, *ARGS[2:], *ARGS[:2])) == plan
    source.write_text(original.replace("[17]", "[17, 19, 23]").replace("width: 11", "width: 13"))
    assert json.loads(call("plan", source))["jobs"] == jobs
    invalid = base / "invalid"
    for writes in [
        [WIDTH + "=11", WIDTH + "=11"],
        [SEEDS + "=[1]", SEEDS + "/0=2"],
        [SEEDS + "/0=2", SEEDS + "=[1]"],
        ['/model/parameters/boundary="periodic"'],
        [WIDTH + '="13"'],
        [WIDTH + "=0"],
        [WIDTH + "=oops"],
        [SEEDS + "=[2,2]"],
        [SEEDS + "/1=2"],
        ['/study/id="moved"'],
        ["/model/parameters/typo=1"],
    ]:
        args = [part for write in writes for part in ("--set", write)]
        call("run", moved, invalid, *args, fail=True)
        assert not invalid.exists()
    out = base / "campaign"
    call("run", moved, out, *ARGS)
    assert (out / "study.yaml").read_text() == original
    out = out.rename(base / "relocated")
    summary = out / "reports/summary.json"
    before = read(summary)
    assert before["completed"] == 6 and before["overrides"] == EDITS
    assert [r["run_id"] for r in before["runs"]] == [j["run_id"] for j in jobs]
    call("reindex", out)
    call("resume", out)
    assert read(summary) == before
    child = base / "restored"
    call("restore", out, "12", child)
    assert read(child / "study.lock.json")["overrides"] == EDITS
    lock = out / "study.lock.json"
    altered = read(lock)
    altered["overrides"][WIDTH] = 12
    lock.write_text(json.dumps(altered))
    call("reindex", out, fail=True)

    manifest = base / "project.json"
    project = base / "lab"
    doc = read(ROOT / "examples/project.json")
    task = {"id": "life", "kind": "study", "recipe": moved.name, "overrides": EDITS}
    doc["tasks"] = [task]
    manifest.write_text(json.dumps(doc))
    planned = json.loads(call("project", "plan", manifest))["tasks"][0]
    assert planned["jobs"] == jobs and planned["study"] == plan["study_sha256"]
    call("project", "create", project)
    call("project", "submit", project, manifest)
    task["overrides"] = {SEEDS: [1], SEEDS + "/0": 2}
    manifest.write_text(json.dumps(doc))
    assert "conflicting overrides" in call("project", "plan", manifest, fail=True)
    task["plugin"] = "custom"
    manifest.write_text(json.dumps(doc))
    assert "plugin recipes do not accept" in call("project", "plan", manifest, fail=True)
    moved.unlink()
    call("project", "run", project)
    inspected = json.loads(call("project", "inspect", project, "mixed/life"))
    assert inspected["state"] == "completed" and inspected["planned_runs"] == jobs
    assert inspected["attempts"][0]["report"]["overrides"] == EDITS

    external = base / "external"
    call(
        "run",
        ROOT / "examples/acceptance/E01/study.yaml",
        external,
        "--engine",
        ENGINE,
        "--set",
        '/model/parameters/fault="none"',
    )
    report = read(external / "reports/summary.json")
    assert report["completed"] == 3 and report["retried"] == 0
