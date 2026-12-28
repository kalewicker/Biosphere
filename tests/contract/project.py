"""Public project surface, engine identity, scheduling, restart and offline reconstruction."""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0):
    p = subprocess.run(
        [CLI, "project", *args], capture_output=True, text=True, timeout=120, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-1200:])
    return json.loads(p.stdout) if code != 2 else p.stderr


def manifest(tmp, tasks, name="test", **limits):
    doc = json.loads((EXAMPLES / "project.json").read_bytes())
    doc["name"] = name
    doc["limits"].update(limits)
    doc["tasks"] = tasks
    path = tmp / "manifest.json"
    path.write_text(json.dumps(doc))
    return path


def result(root, t):
    return root / "attempts" / t["attempts"][-1]["id"] / "result"


def mixed(tmp):
    root = tmp / "mixed"
    example = EXAMPLES / "project.json"
    plan = call("plan", example)
    assert [t["profile"] for t in plan["tasks"][:2]] == ["life", "external"]
    tasks = {task["key"]: task for task in plan["tasks"]}
    assert tasks["mixed/life"]["clock"] == tasks["mixed/edit"]["clock"]
    assert "clock" not in tasks["mixed/external"]
    first = call("submit", root, example)
    assert first == call("submit", root, example)
    call("pause", root)
    assert all(not t["attempts"] for t in call("run", root, code=1)["tasks"].values())
    partial = call("resume", root, "--limit", "1", code=1)["tasks"]
    assert (
        partial["mixed/life"]["state"] == "completed" and not partial["mixed/external"]["attempts"]
    )
    tasks = [
        {"id": k, "kind": k} for k in ("discovery", "coupled", "neural", "specimens", "distributed")
    ]
    tasks.extend(
        [
            {"id": "growth", "kind": "study", "recipe": str(EXAMPLES / "growth.yaml")},
            {
                "id": "extend",
                "kind": "restore",
                "source": "growth",
                "step": "latest",
                "edge_cap": 40,
            },
            {"id": "scales", "kind": "evaluate", "input": str(EXAMPLES / "histograms.json")},
            {"id": "same", "kind": "study", "recipe": str(EXAMPLES / "life.yaml")},
        ]
    )
    tasks.append(
        {
            "id": "late",
            "kind": "fork",
            "source": "mixed/life",
            "plan": str(EXAMPLES / "life-fork.json"),
        }
    )
    second = manifest(tmp, tasks)
    call("plan", second, "--project", root)
    call("submit", root, second)
    snapshot = call("run", root, code=1)
    rows = snapshot["tasks"]
    assert {k: t["state"] for k, t in rows.items() if t["state"] != "completed"} == {
        "test/growth": "stopped"
    }, rows
    life = rows["mixed/life"]
    same = rows["test/same"]
    assert life["experiment"] == same["experiment"] and life["job"] != same["job"]
    assert life["campaign"] != same["campaign"]
    assert rows["test/late"]["experiment"] == rows["mixed/edit"]["experiment"]
    assert rows["test/discovery"]["attempts"][0]["counts"]["trial complete"] == 432
    assert rows["test/neural"]["attempts"][0]["counts"]["arm/founder scored"] == 40
    assert rows["test/distributed"]["attempts"][0]["counts"]["scene accepted"] == 2
    ext = call("inspect", root, "mixed/external")["attempts"][0]["report"]
    assert ext["completed"] == 3 and len(ext["attempts"]) == 4 and ext["failed_attempts"] == 1
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert not db.execute(
            "SELECT a.id FROM run_attempts a LEFT JOIN runs r USING(attempt,run) WHERE r.run IS NULL"
        ).fetchall()
        assert rows["mixed/external"]["attempts"][0]["engine_campaign"] == ext["campaign_id"]
        assert db.execute("SELECT head FROM snapshot").fetchone() == (snapshot["head"],)
        assert db.execute("SELECT count(*) FROM runs WHERE unit='trial'").fetchone() == (432,)
        assert db.execute(
            "SELECT count(*) FROM run_attempts WHERE selected AND attempt=?",
            (rows["mixed/external"]["selected"],),
        ).fetchone() == (3,)
        assert not db.execute(
            "SELECT run FROM run_attempts WHERE selected GROUP BY attempt,run HAVING count(*)>1"
        ).fetchall()
        assert (
            db.execute("SELECT count(*) FROM artifacts WHERE path LIKE '%.life'").fetchone()[0] > 0
        )
    for base in (root, result(root, life), result(root, rows["mixed/external"])):
        shutil.rmtree(base / "reports")
        (base / "catalog.sqlite").unlink()
    assert call("reindex", root) == snapshot
    assert call("run", root, code=1) == snapshot
    assert "432" in (root / "reports/summary.md").read_text()
    next(result(root, life).rglob("*.life")).write_bytes(b"changed")
    assert "changed evidence" in call("reindex", root, code=2)


def admission(tmp):
    root = tmp / "controls"
    study = {"id": "one", "kind": "study", "recipe": str(EXAMPLES / "life.yaml")}
    external = {
        "id": "ext",
        "kind": "study",
        "recipe": str(EXAMPLES / "acceptance/E01/study.yaml"),
        "engine": "seed-square",
    }
    for doc, limits in [
        ([study], {"host_mib": 511}),
        ([study], {"disk_mib": 15}),
        ([study, study], {}),
        ([dict(study, after=["absent"])], {}),
        (
            [
                external,
                {
                    "id": "bad",
                    "kind": "fork",
                    "source": "ext",
                    "plan": str(EXAMPLES / "life-fork.json"),
                },
            ],
            {},
        ),
    ]:
        call("submit", root, manifest(tmp, doc, **limits), code=2)
        assert not root.exists()
    frozen = tmp / "frozen.yaml"
    shutil.copy(EXAMPLES / "life.yaml", frozen)
    tasks = [
        dict(study, recipe=str(frozen)),
        dict(study, id="first", priority=9),
        dict(study, id="cancel"),
        dict(study, id="blocked", after=["cancel"]),
    ]
    call("submit", root, manifest(tmp, tasks, host_mib=512))
    call("submit", root, manifest(tmp, [study], host_mib=512), code=2)
    frozen.unlink()
    call("cancel", root, "test/cancel")
    rows = call("run", root, code=1)["tasks"]
    assert rows["test/blocked"]["state"] == "blocked"
    assert (
        rows["test/first"]["attempts"][0]["finished"] <= rows["test/one"]["attempts"][0]["started"]
    )
    assert rows["test/one"]["state"] == "completed"
    with closing(sqlite3.connect(root / "journal.sqlite")) as db, db:
        db.execute("DELETE FROM events WHERE seq=(SELECT max(seq) FROM events)")
    assert "journal" in call("status", root, code=2)


def retries(tmp):
    root = tmp / "retry"
    engine = tmp / "worker"
    shutil.copy(CLI.parent / "seed-square", engine)
    task = {
        "id": "x",
        "kind": "study",
        "recipe": str(EXAMPLES / "acceptance/E01/study.yaml"),
        "engine": str(engine),
        "max_attempts": 2,
    }
    call("submit", root, manifest(tmp, [task]))
    engine.write_bytes(b"replaced")
    failed = call("run", root, code=1)["tasks"]["test/x"]
    assert "implementation changed" in failed["attempts"][0]["reason"]
    shutil.copy(CLI.parent / "seed-square", engine)
    call("retry", root, "test/x", "wrong", code=2)
    call("retry", root, "test/x", failed["attempts"][0]["id"])
    final = call("run", root)["tasks"]["test/x"]
    assert [a["state"] for a in final["attempts"]] == ["failed", "completed"]
    assert final["selected"] == final["attempts"][1]["id"]
    engine.unlink()
    call("reindex", root)
    md = (root / "reports/summary.md").read_text()
    assert "| 1 | 2 | 1 | 1 |" in md
    assert "| test/x | 3 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 1 | 4 | 1 |" in md
    for attempt in final["attempts"]:
        assert f"`{attempt['id']}` | {attempt['state']}" in md


def disconnect(tmp):
    root = tmp / "disconnect"
    recipe = tmp / "delayed.yaml"
    recipe.write_text(
        (EXAMPLES / "acceptance/E01/study.yaml").read_text().replace("kill_first", "delay_first")
    )
    call(
        "submit",
        root,
        manifest(
            tmp, [{"id": "x", "kind": "study", "recipe": str(recipe), "engine": "seed-square"}]
        ),
    )
    with subprocess.Popen([CLI, "project", "run", root], stdout=subprocess.DEVNULL) as proc:
        deadline = time.monotonic() + 12
        while not any(
            "seed 2" in p.read_text()
            for p in root.glob("attempts/*/result/runs/*/attempts/1/logs/stderr.log")
        ):
            assert time.monotonic() < deadline and proc.poll() is None
            time.sleep(0.01)
        proc.kill()
        proc.wait()
    assert "active" in call("run", root, code=2)
    assert call("status", root)["tasks"]["test/x"]["state"] == "running"
    while True:
        p = subprocess.run(
            [CLI, "project", "resume", root], capture_output=True, timeout=10, check=False
        )
        if p.returncode == 0:
            break
        assert b"active" in p.stderr and time.monotonic() < deadline, p.stderr
        time.sleep(0.05)
    row = json.loads(p.stdout)["tasks"]["test/x"]
    assert len(row["attempts"]) == 1 and row["attempts"][0]["recoveries"] == 1
    assert row["attempts"][0]["counts"] == {"run completed": 3, "attempts": 3}


def native_resume(tmp):
    # Model a cut after the first launch was committed and before its outcome.
    original = tmp / "original"
    partial = tmp / "partial"
    subprocess.run([CLI, "run", EXAMPLES / "life.yaml", original], check=True, capture_output=True)
    partial.mkdir()
    for name in ("study.yaml", "study.lock.json"):
        shutil.copy(original / name, partial / name)
    lock = json.loads((partial / "study.lock.json").read_bytes())
    first = Path("runs") / lock["jobs"][0]["run_id"] / "attempts/1"
    (partial / first).mkdir(parents=True)
    for name in ("execution.json", "input.json"):
        shutil.copy(original / first / name, partial / first / name)
    for _ in range(2):
        proc = subprocess.run([CLI, "resume", partial], capture_output=True, check=False)
        assert proc.returncode == 1, proc.stderr
        report = json.loads((partial / "reports/summary.json").read_bytes())
        assert [a["reason"] for a in report["attempts"]] == ["interrupted", "normal_exit"]
        assert report["completed"] == 1 and report["failed"] == 1


def hardware(tmp):
    backend = sys.argv[2]
    source = tmp / "device.yaml"
    source.write_text(
        (EXAMPLES / "life.yaml").read_text().replace("backend: cpu", "backend: " + backend)
    )
    tasks = [{"id": key, "kind": "study", "recipe": str(source)} for key in ("one", "two")]
    root = tmp / "accelerated"
    assert "capacity" in call(
        "submit", root, manifest(tmp, tasks, host_mib=1024, device_mib=127), code=2
    )
    call("submit", root, manifest(tmp, tasks, host_mib=1024, device_mib=256))
    rows = call("run", root)["tasks"]
    assert rows["test/one"]["attempts"][0]["finished"] <= rows["test/two"]["attempts"][0]["started"]
    for key in rows:
        assert call("inspect", root, key)["attempts"][0]["report"]["backend"] == backend


if not __debug__:
    raise RuntimeError("contract tests require assertions")
with TemporaryDirectory() as directory:
    for test in (
        (hardware,) if len(sys.argv) > 2 else (native_resume, admission, retries, disconnect, mixed)
    ):
        test(Path(directory))
