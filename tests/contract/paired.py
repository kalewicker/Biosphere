"""DIS02. Admit a Life fork only with its exact selected run and intact checkpoint."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def project(*args, code=0):
    p = subprocess.run([CLI, "project", *args], capture_output=True, timeout=60, check=False)
    assert p.returncode == code, (args, p.stderr, p.stdout[-400:])
    return p.stderr.decode() if code == 2 else json.loads(p.stdout)


def blocked(snapshot, key, reason):
    row = snapshot["tasks"]["pairs/" + key]
    assert row["state"] == "blocked" and row["waiting_for"] == ["pairs/life"]
    assert row["block_reason"] == reason and not row["attempts"]
    assert row["blocked_arms"] == ["control", "sham", "intervention"]


with TemporaryDirectory() as d:
    tmp = Path(d)
    root = tmp / "study"
    plan = json.loads((EXAMPLES / "project.json").read_text())
    op = json.loads((EXAMPLES / "life-fork.json").read_text())
    tasks = [{"id": "life", "kind": "study", "recipe": str(EXAMPLES / "life.yaml")}]
    for key, edit in [
        ("ok", {}),
        ("seed", {"seed": 18}),
        ("tick", {"tick": 4}),
        ("arm", {"treatment": "elsewhere"}),
    ]:
        (tmp / (key + ".json")).write_text(json.dumps(dict(op, **edit)))
        tasks.append({"id": key, "kind": "fork", "source": "life", "plan": key + ".json"})
    tasks.append({"id": "observer", "kind": "observe", "source": "tick"})
    path = tmp / "pairs.json"
    path.write_text(json.dumps(dict(plan, name="pairs", tasks=tasks)))
    project("submit", root, path)
    snapshot = project("run", root, "--limit", "1", code=1)
    blocked(snapshot, "seed", "parent run unavailable")
    blocked(snapshot, "arm", "parent run unavailable")
    blocked(snapshot, "tick", "parent checkpoint unavailable")
    assert snapshot["tasks"]["pairs/observer"]["state"] == "blocked"
    assert snapshot["tasks"]["pairs/ok"]["state"] == "queued"
    assert snapshot["blocked_runs"] == 9
    parent = project("inspect", root, "pairs/life")["attempts"][0]
    run = next(r for r in parent["report"]["runs"] if r["treatment"] == "torus")
    frame = root / parent["path"] / "result" / run["source"] / "output/12.life"
    raw = frame.read_bytes()
    before = (root / "reports/summary.json").read_bytes()
    frame.unlink()
    for damage in ("missing", "changed"):
        if damage == "changed":
            frame.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        assert "changed evidence" in project("run", root, code=2)
        status = project("status", root)
        assert status["head"] == snapshot["head"]
        blocked(status, "ok", "parent evidence missing or changed")
        assert (root / "reports/summary.json").read_bytes() == before
        assert len(list((root / "attempts").iterdir())) == 1
    frame.write_bytes(raw)
    (root / parent["path"] / "result/reports/summary.json").unlink()
    blocked(project("status", root), "ok", "parent evidence missing or changed")
    rebuilt = project("reindex", root)
    assert rebuilt["blocked_runs"] == 9 and rebuilt["tasks"]["pairs/ok"]["state"] == "queued"
    assert (
        "| Total | 14 | 2 | 2 | 0 | 0 | 0 | 0 | 12 |" in (root / "reports/summary.md").read_text()
    )
    result = project("run", root, code=1)
    assert result["blocked_runs"] == 9
    child = project("inspect", root, "pairs/ok")
    assert len(child["attempts"]) == 1 and child["state"] == "completed"
    report = child["attempts"][0]["report"]
    assert (
        report["comparison"]["control_matches_parent"]
        and report["comparison"]["sham_matches_control"]
    )
    assert [r["treatment"] for r in report["runs"]] == ["control", "sham", "intervention"]
    assert project("reindex", root)["blocked_runs"] == 9
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM tasks WHERE state='blocked'").fetchone() == (4,)
    assert "| Total | 14 | 5 | 5 | 0 | 0 | 0 | 0 | 9 |" in (root / "reports/summary.md").read_text()
