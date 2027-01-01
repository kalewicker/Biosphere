"""Exercise the public CLI with real processes and a new private working directory."""
import hashlib
import json
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
CLI, ENGINE = map(Path, sys.argv[1:])
LIFE = ROOT / "examples/life.yaml"
E01 = ROOT / "examples/acceptance/E01/study.yaml"


def call(*args, status=0):
    p = subprocess.run([CLI, *args], capture_output=True, text=True, timeout=10)
    assert p.returncode == status, (args, p.returncode, p.stdout, p.stderr)
    return p.stdout if status == 0 else p.stderr


def load(path):
    return json.loads(path.read_bytes())


def plans(tmp):
    life = LIFE.read_text()
    plan = json.loads(call("plan", LIFE, "--dry-run"))
    assert [j["treatment"] for j in plan["jobs"]] == ["torus", "wall"]
    assert [plan["models"][j["model_sha256"]]["parameters"]["boundary"]
            for j in plan["jobs"]] == ["periodic", "fixed_zero"]
    other = tmp / "duplicate.yaml"
    other.write_text("# non-semantic change\n" + life)
    assert plan == json.loads(call("plan", other))
    for old, new, error in [
        ("width: 11", "width: 11\n    width: 12", "duplicate key"),
        ("lattice.life", "lattice.missing", "unknown engine"),
        ("fixed_zero", "wrap", "expected one of"),
        ('boundary": fixed', 'missing": fixed', "required"),
        ("max_workers: 1", "max_workers: 2", "max_workers"),
        ("[17]", "[17, 17]", "duplicate seed"),
        ("width: 11", 'width: "11"', "expected integer"),
        ("width: 11", "width: 3\n    mystery: 4", "unknown property"),
        ("width: 11", "width: !custom 11", "tags"),
        ("[1, 0]", "[11, 0]", "out of bounds"),
        ("backend: cpu", "backend: bogus", "backend"),
    ]:
        assert old in life
        other.write_text(life.replace(old, new))
        assert error in call("validate", other, status=2), new
    refused = tmp / "unsupported"
    assert "omit --engine" in call("run", LIFE, refused, "--engine", ENGINE, status=2)
    assert not refused.exists()


def recovery(tmp):
    root = tmp / "campaign with spaces"
    call("run", E01, root, "--engine", ENGINE)
    assert (root / "study.yaml").read_bytes() == E01.read_bytes()
    lock = load(root / "study.lock.json")
    assert lock["binary_sha256"] == hashlib.sha256(ENGINE.read_bytes()).hexdigest()
    summary = root / "reports/summary.json"
    md = root / "reports/summary.md"
    before = summary.read_bytes(), md.read_bytes()
    results = load(summary)
    assert [r["value"] for r in results["runs"]] == [1, 4, 9]
    assert [a["seed"] for a in results["attempts"]] == [1, 2, 2, 3]
    assert results["failed_attempts"] == results["retried"] == 1
    assert [a["ordinal"] for a in results["attempts"]] == [1, 1, 2, 1]
    assert len({a["attempt_id"] for a in results["attempts"]}) == 4
    crash = results["attempts"][1]
    expected = ("worker_exception", -1073741819) if sys.platform == "win32" else ("worker_signal", signal.SIGKILL)
    assert (crash["reason"], crash["code"]) == expected
    assert "seed 2" in (root / crash["path"] / "logs/stderr.log").read_text()
    assert expected[0] in md.read_text()
    for path in re.findall(r'\]\(([^)]+)\)', md.read_text()):
        assert (md.parent / path).is_file(), path
    (root / "catalog.sqlite").unlink()
    summary.unlink()
    md.unlink()
    call("reindex", root)
    assert before == (summary.read_bytes(), md.read_bytes())
    db = sqlite3.connect(root / "catalog.sqlite")
    assert db.execute("select count(*) from attempts").fetchone() == (4,)
    assert db.execute("select seed, value from attempts join runs using(run_id) "
                      "where selected order by seed").fetchall() == [(1, 1), (2, 4), (3, 9)]
    db.close()
    call("resume", root, "--engine", ENGINE)
    assert before == (summary.read_bytes(), md.read_bytes())
    assert "changed" in call("resume", root, "--engine", CLI, status=2)
    call("run", E01, root, "--engine", ENGINE, status=2)
    attempts = (root / results["runs"][0]["source"]).parent
    for extra, error in [(attempts / "2", "unexpected retry"),
                         (attempts / "3", "gap in attempt journal"),
                         (root / "runs/unknown", "unexpected run")]:
        extra.mkdir()
        message = call("reindex", root, status=2)
        assert error in message, (extra, message)
        extra.rmdir()
        assert before == (summary.read_bytes(), md.read_bytes())
    start = root / crash["path"] / "execution.json"
    data = start.read_bytes()
    start.unlink()
    assert "missing attempt start" in call("resume", root, "--engine", ENGINE, status=2)
    start.write_bytes(data)
    accepted = root / results["runs"][0]["source"] / "output/result.json"
    accepted.write_text(accepted.read_text() + " ")
    assert "corrupt" in call("report", root, status=2)


def recipe(tmp, fault):
    path = tmp / f"{fault}.yaml"
    path.write_text(E01.read_text().replace("kill_first", fault).replace("wall_seconds: 5", "wall_seconds: 1"))
    return path


def failures(tmp):
    for fault, reason in [("malformed", "invalid_output"), ("mismatch", "invalid_output"),
                          ("duplicate", "invalid_output"), ("missing", "invalid_output"),
                          ("timeout", "timeout"), ("exit", "nonzero_exit")]:
        root = tmp / fault
        call("run", recipe(tmp, fault), root, "--engine", ENGINE, status=1)
        call("resume", root, "--engine", ENGINE, status=1)
        summary = load(root / "reports/summary.json")
        assert summary["failed"] == 1 and summary["completed"] == 2
        assert len(summary["attempts"]) == 3 and summary["attempts"][1]["reason"] == reason
        if fault == "missing":
            failed = summary["attempts"][1]
            assert failed["detail"] == "missing_output"
            outcome = root / failed["path"] / "outcome.json"
            assert load(outcome)["detail"] == "missing_output"
            assert "missing_output" in (root / "reports/summary.md").read_text()
            call("reindex", root, status=1)
            db = sqlite3.connect(root / "catalog.sqlite")
            assert db.execute("select reason, detail, selected from attempts where state='failed'").fetchall() == [
                ("invalid_output", "missing_output", 0)]
            db.close()
            # Recreate the pre-SYS06 manifest in this disposable fixture.
            legacy = load(outcome)
            legacy["reason"] = legacy.pop("detail")
            outcome.write_text(json.dumps(legacy))
            call("reindex", root, status=1)
            historical = load(root / "reports/summary.json")["attempts"][1]
            assert historical["reason"] == "missing_output" and "detail" not in historical
            assert load(outcome) == legacy
        assert "value" not in summary["runs"][1]
        assert "| failed | missing |" in (root / "reports/summary.md").read_text()


def interrupted(tmp):
    root = tmp / "interrupted"
    with subprocess.Popen([CLI, "run", recipe(tmp, "delay_first"), root, "--engine", ENGINE]) as proc:
        deadline = time.monotonic() + 8
        while not any("seed 2" in p.read_text() for p in root.glob("runs/*/attempts/1/logs/stderr.log")):
            assert time.monotonic() < deadline and proc.poll() is None
            time.sleep(0.01)
        assert "busy" in call("report", root, status=2)
        proc.kill()
        proc.wait()
    # Wait until the orphan has released the campaign lease.
    while True:
        result = subprocess.run([CLI, "report", root], capture_output=True, text=True, timeout=5)
        if result.returncode == 1:
            break
        assert "busy" in result.stderr and time.monotonic() < deadline, result
        time.sleep(0.05)
    partial = load(root / "reports/summary.json")
    assert partial["completed"] == 1 and partial["pending"] == 2
    call("resume", root, "--engine", ENGINE)
    final = load(root / "reports/summary.json")
    assert [a["reason"] for a in final["attempts"]] == [
        "normal_exit", "interrupted", "normal_exit", "normal_exit"]
    assert [r["value"] for r in final["runs"]] == [1, 4, 9]


if not __debug__:
    raise RuntimeError("contract tests require Python assertions")
with tempfile.TemporaryDirectory() as workspace:
    for test in (plans, recovery, failures, interrupted):
        test(Path(workspace))
        print(test.__name__, "passed")
