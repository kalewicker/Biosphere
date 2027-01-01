"""Exercise live observation isolation and replay through the installed CLI."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
if os.name == "nt":
    os.environ["BIOSPHERE_PYTHON"] = sys.executable
ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / "examples"
WORKER = ROOT / "tests/fixtures/live_worker.py"


def call(*args, code=0):
    p = subprocess.run([CLI, *args], text=True, capture_output=True, timeout=20, check=False)
    if p.returncode != code and args[0] == "run":
        for log in Path(args[2]).glob("runs/*/attempts/*/outcome.json"):
            print(log.read_bytes(), (log.parent / "logs/stderr.log").read_bytes()[-512:])
    assert p.returncode == code, (args, p.returncode, p.stderr)
    return p.stderr if code == 2 else p.stdout


def recipe(tmp, name):
    path = tmp / (name + ".yaml")
    doc = (EX / "live/walk.yaml").read_text().replace("steps: 20", "fault: " + name)
    if name == "timeout":
        doc = doc.replace("wall_seconds: 15", "wall_seconds: 1")
    path.write_text(doc)
    return path


def read(path):
    return json.loads(path.read_bytes())


def snapshot(*args):
    return json.loads(call(*args))


def watch(proc, args):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        assert proc.poll() is None
        rows = snapshot(*args)["attempts"]
        if rows and rows[0]["progress"]:
            assert not rows[0]["sealed"]
            assert rows[0]["progress"]["latest"] == {"tick": 1, "total": 4, "seq": 1, "value": -1}
            return rows[0]
        time.sleep(0.02)
    raise AssertionError("progress unavailable before completion")


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    root = tmp / "live"
    path = recipe(tmp, "hold")
    bad = tmp / "unsupported.yaml"
    bad.write_text(path.read_text().replace("adapter_level: 2", "adapter_level: 6"))
    call("validate", bad, code=2)
    with subprocess.Popen([CLI, "run", path, root, "--engine", WORKER]) as proc:
        deadline = time.monotonic() + 5
        while not (root / "study.lock.json").exists():
            assert time.monotonic() < deadline and proc.poll() is None
            time.sleep(0.01)
        row = watch(proc, ["progress", root])
        attempt = root / "runs" / row["run_id"] / "attempts/1"
        assert not (attempt / "outcome.json").exists()
        assert all(b"patch" in p.read_bytes() for p in (attempt / "logs").glob("*.log"))
        (attempt / "output/release").touch()
        assert proc.wait(timeout=10) == 0
    sealed = snapshot("progress", root)["attempts"][0]
    assert sealed["sealed"] and sealed["progress"]["count"] == 2
    journal = attempt / "progress.json"
    assert [p["seq"] for p in read(journal)["points"]] == [1, 2]
    # The preview is distinct from the accepted, validated endpoint.
    assert sealed["progress"]["latest"]["value"] == 7
    assert snapshot("query", root, "0", "0")["rows"][0]["value"] == 42
    before = (root / "reports/summary.json").read_bytes()
    assert "progress.json" in (root / "reports/summary.md").read_text()
    (root / "catalog.sqlite").unlink()
    call("reindex", root)
    assert before == (root / "reports/summary.json").read_bytes()
    journal.write_bytes(journal.read_bytes().replace(b'"value":7', b'"value":8'))
    for command in ("progress", "reindex"):
        assert "receipt mismatch" in call(command, root, code=2)

    for fault in (
        "version",
        "stale",
        "request",
        "run",
        "command",
        "gap",
        "backwards",
        "total",
        "conflict",
        "fractional",
        "boolean",
        "reference",
        "overflow",
        "flood",
        "oversized",
        "truncated",
        "incomplete",
        "logs",
        "timeout",
    ):
        campaign = tmp / fault
        call("run", recipe(tmp, fault), campaign, "--engine", WORKER, code=1)
        report = read(campaign / "reports/summary.json")
        assert report["failed"] == 1 and len(report["attempts"]) == 1
        a = report["attempts"][0]
        assert a["reason"] == ("timeout" if fault == "timeout" else "invalid_progress"), (fault, a)
        assert not a["selected"]
        if fault == "logs":
            assert a["progress"] is None
        call("reindex", campaign, code=1)

    maximum = tmp / "limit"
    call("run", recipe(tmp, "limit"), maximum, "--engine", WORKER)
    assert snapshot("progress", maximum)["attempts"][0]["progress"]["count"] == 256
    retry = tmp / "retry"
    call("run", recipe(tmp, "retry"), retry, "--engine", WORKER)
    attempts = snapshot("progress", retry)["attempts"]
    assert [a["progress"]["count"] for a in attempts] == [1, 2]
    assert attempts[0]["attempt_id"] != attempts[1]["attempt_id"]
    legacy = tmp / "legacy"
    engine = CLI.with_name("seed-square" + CLI.suffix)
    if not engine.exists():
        engine = CLI.parents[1] / "libexec/biosphere/seed-square"
    call("run", EX / "acceptance/E01/study.yaml", legacy, "--engine", engine)
    assert not snapshot("progress", legacy)["available"]
    assert not list(legacy.rglob("progress.json"))

    example = tmp / "example"
    installed = CLI.parents[1] / "share/biosphere/examples/live"
    live = installed if installed.is_dir() else EX / "live"
    call("run", live / "walk.yaml", example, "--engine", live / "walk.py")
    observed = snapshot("progress", example)["attempts"][0]["progress"]
    assert observed["count"] == observed["latest"]["tick"] == 20
    assert snapshot("query", example, "0", "0")["rows"][0]["value"] == observed["latest"]["value"]

    if "--campaign-only" in sys.argv:
        sys.exit(0)

    project = tmp / "project"
    manifest = tmp / "manifest.json"
    doc = read(EX / "project.json")
    doc.update(
        name="live",
        tasks=[{"id": "stream", "kind": "study", "recipe": str(path), "engine": str(WORKER)}],
    )
    manifest.write_text(json.dumps(doc))
    call("project", "submit", project, manifest)
    args = ["project", "progress", project, "live/stream"]
    assert snapshot(*args)["attempts"] == []
    with subprocess.Popen([CLI, "project", "run", project], stdout=subprocess.DEVNULL) as proc:
        watch(proc, args)
        next(project.glob("attempts/*/result/runs/*/attempts/1/output")).joinpath("release").touch()
        assert proc.wait(timeout=10) == 0
    assert snapshot(*args)["attempts"][0]["progress"]["count"] == 2
    call("project", "reindex", project)
    assert "[progress]" in (project / "reports/summary.md").read_text()
