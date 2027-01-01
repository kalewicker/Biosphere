"""SYS19. Real external workers, safe-point restoration and uncertain delivery."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
if os.name == "nt":
    os.environ["BIOSPHERE_PYTHON"] = sys.executable
EX = Path(__file__).resolve().parents[2] / "examples"
live = CLI.parents[1] / "share/biosphere/examples/live"
if not live.is_dir():
    live = EX / "live"
worker = live / "stateful.py"


def call(*args, code=0):
    proc = subprocess.run(
        [CLI, *map(str, args)], check=False, capture_output=True, text=True, timeout=30
    )
    assert proc.returncode == code, (args, proc.returncode, proc.stdout[-200:], proc.stderr)
    return proc.stderr if code == 2 else proc.stdout


def read(path):
    return json.loads(path.read_bytes())


def report(root):
    return read(root / "reports/summary.json")


def recipe(folder, level, fault="normal", delay=0):
    source = (live / "stateful.yaml").read_text()
    path = folder / f"walk-{level}-{fault}-{delay}.yaml"
    path.write_text(
        source.replace("adapter_level: 5", f"adapter_level: {level}").replace(
            "steps: 20, delay_ms: 50", f"steps: 12, delay_ms: {delay}, fault: {fault}"
        )
    )
    return path


def points(root):
    return read(next(root.glob("runs/*/attempts/1/progress.json")))["points"]


def restore(root, tick, child, patch=None, code=0):
    extra = [] if patch is None else ["--patch", json.dumps(patch)]
    return call("restore", root, tick, child, "--engine", worker, *extra, code=code)


def progress(root):
    return json.loads(call("progress", root))


with TemporaryDirectory() as temp:
    tmp = Path(temp)
    legacy = tmp / "legacy"
    batch = CLI.with_name("seed-square" + CLI.suffix)
    if not batch.exists():
        batch = CLI.parents[1] / "libexec/biosphere/seed-square"
    call("run", EX / "acceptance/E01/study.yaml", legacy, "--engine", batch)
    assert not any(progress(legacy)["capabilities"].values())
    for action in (["inspect", legacy, "latest"], ["pause", legacy]):
        assert "unavailable" in call(*action, code=2)
    assert "unavailable" in restore(legacy, 0, tmp / "no", code=2)
    for level in (3, 4, 5):
        parent = tmp / f"parent{level}"
        call("run", recipe(tmp, level), parent, "--engine", worker)
        caps = progress(parent)["capabilities"]
        assert caps == {
            "progress": True,
            "pause": True,
            "restore": True,
            "inspect": level >= 4,
            "patch": level >= 5,
        }
        ref = points(parent)
        child = tmp / f"child{level}"
        restore(parent, 4, child)
        assert points(child) == [{**p, "seq": i} for i, p in enumerate(ref[4:], 1)]
        assert report(child)["restore"]["parent"] == report(parent)["campaign_id"]
        assert report(child)["runs"][0]["value"] == report(parent)["runs"][0]["value"]
        assert report(child)["checkpoints"][0]["step"] == 4
        if level == 3:
            assert "unavailable" in call("inspect", parent, 4, code=2)
        else:
            view = json.loads(call("inspect", parent, 4))[0]["view"]
            assert view == {"type": "int64", "fields": {"position": ref[4]["value"]}}
        patch = {"field": "position", "expected": ref[4]["value"], "delta": 7}
        if level < 5:
            assert "unavailable" in restore(parent, 4, tmp / "no", patch, code=2)
    assert "precondition" in restore(parent, 4, tmp / "no", {**patch, "expected": 99}, code=2)
    assert "overflow" in restore(parent, 4, tmp / "no", {**patch, "delta": 2**63 - 1}, code=2)
    assert "no common" in restore(parent, 99, tmp / "no", code=2)
    assert not (tmp / "no").exists()
    for fault, retries in (
        ("drop_ack", 0),
        ("drop_request", 1),
        ("stale_status", 1),
        ("silence", 0),
    ):
        source = tmp / fault
        target = tmp / (fault + "-edit")
        call("run", recipe(tmp, 5, fault), source, "--engine", worker)
        failed = fault == "silence"
        restore(source, 4, target, patch, code=int(failed))
        saved = report(target)
        assert len(saved["attempts"]) == 1
        attempt = saved["attempts"][0]
        command = attempt["command"]
        assert command["status_queries"] == 1 and command["retries"] == retries
        assert command["patch"] == patch and command["tick"] == 4
        with closing(sqlite3.connect(target / "catalog.sqlite")) as db:
            assert db.execute("SELECT request_id,tick,state FROM external_commands").fetchall() == [
                (command["request_id"], 4, command["state"])
            ]
        if failed:
            assert command["state"] == "unconfirmed" and not attempt["selected"]
            call("resume", target, "--engine", worker, code=1)
        else:
            assert command["state"] == "applied" and attempt["selected"]
            assert [p["value"] for p in points(target)] == [p["value"] + 7 for p in ref[4:]]
            state = read(target / attempt["path"] / "states/1.bin")
            assert state["commands"] == {command["request_id"]: patch}
            assert state["position"] == patch["expected"] + 7
        shutil.rmtree(source)
        (target / "catalog.sqlite").unlink()
        call("reindex", target, code=int(failed))
        assert report(target) == saved
        journal = target / attempt["path"] / "command.json"
        journal.write_text(json.dumps({**command, "retries": 99}))
        assert "command receipt" in call("reindex", target, code=2)

    # A signal after mutation is ambiguous. The ordinary crash retry policy
    # must never replay that edit in a new worker, including on later resume.
    crashing = tmp / "crash.py"
    crashing.write_text(
        worker.read_text(encoding="utf-8").replace(
            'state["commands"][key] = patch',
            """state["commands"][key] = patch
            import os, signal
            if os.name == "nt":
                import ctypes
                ctypes.windll.kernel32.ExitProcess(0xC0000005)
            os.kill(os.getpid(), signal.SIGKILL)""",
        ),
        encoding="utf-8",
    )
    crashing.chmod(0o755)
    original = tmp / "before-crash"
    edited = tmp / "after-crash"
    call("run", recipe(tmp, 5), original, "--engine", crashing)
    call("restore", original, 4, edited, "--engine", crashing, "--patch", json.dumps(patch), code=1)
    call("resume", edited, "--engine", crashing, code=1)
    history = report(edited)["attempts"]
    reason = "worker_exception" if os.name == "nt" else "worker_signal"
    assert len(history) == 1 and history[0]["reason"] == reason, history
    assert history[0]["command"]["state"] == "unconfirmed"
    paused = tmp / "paused"
    path = recipe(tmp, 4, delay=100)
    with subprocess.Popen([CLI, "run", path, paused, "--engine", worker]) as proc:
        deadline = time.monotonic() + 8
        while not list(paused.glob("runs/*/attempts/1/progress.json")):
            assert proc.poll() is None and time.monotonic() < deadline
            time.sleep(0.01)
        assert json.loads(call("inspect", paused, "latest"))[0]["tick"] >= 0
        assert json.loads(call("pause", paused))["requested"]
        assert proc.wait(timeout=8) == 1
    assert report(paused)["stopped"] == 1 and report(paused)["attempts"][0]["reason"] == "paused"
    assert json.loads(call("query", paused, 0, 0))["rows"][0]["value"] is None
    continued = tmp / "continued"
    restore(paused, "latest", continued)
    assert points(continued)[0]["tick"] == points(paused)[-1]["tick"] < 12
    assert points(continued)[-1]["sha256"] == ref[-1]["sha256"]
    next(paused.glob("runs/*/attempts/1/states/1.bin")).write_bytes(b"broken")
    assert "digest mismatch" in restore(paused, 0, tmp / "no", code=2)
    assert "digest mismatch" in call("reindex", paused, code=2)
    next(continued.glob("runs/*/restore.bin")).write_bytes(b"broken")
    assert "digest mismatch" in call("reindex", continued, code=2)

    if "--campaign-only" in sys.argv:
        sys.exit(0)

    doc = read(EX / "project.json")
    doc.update(
        name="live",
        tasks=[
            {
                "id": "walk",
                "kind": "study",
                "recipe": str(recipe(tmp, 5, "drop_ack")),
                "engine": str(worker),
            },
            {"id": "branch", "kind": "restore", "source": "walk", "step": 4, "patch": patch},
        ],
    )
    manifest = tmp / "project.json"
    manifest.write_text(json.dumps(doc))
    project = tmp / "lab"
    call("project", "submit", project, manifest)
    run = json.loads(call("project", "run", project))
    status = json.loads(call("project", "progress", project, "live/branch"))
    assert status["attempts"][0]["progress"]["command"]["status_queries"] == 1
    assert run == json.loads(call("project", "reindex", project))
    assert "[command applied]" in (project / "reports/summary.md").read_text()
