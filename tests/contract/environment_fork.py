"""Check cross-clock effects, exact matching, frozen plans and missing comparisons."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def project(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, timeout=60, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-1000:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def report(key):
    return project("inspect", root, key)["attempts"][0]["report"]


def recovery(tmp, path):
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime.plan import file_id
    from runtime.plugin import publish
    from runtime.project import Project

    lab = Project(tmp / "interrupted", tmp / "bin")
    lab.submit(path)

    def interrupt(checkpoint, value):
        publish(checkpoint, value)
        if checkpoint.parent.name == "treatment" and checkpoint.name == "10.json":
            raise RuntimeError("cut")

    try:
        with patch("runtime.plugin.publish", interrupt):
            lab.run()
    except RuntimeError as e:
        assert str(e) == "cut"
    else:
        raise AssertionError("interruption point not reached")
    task = lab.status()["tasks"]["branches/valve"]
    assert task["state"] == "running"
    out = lab.root / "attempts" / task["attempts"][0]["id"] / "result"
    existing = {p: file_id(p) for p in out.rglob("*.json")}
    # Recovery must also wait for the original source, without consuming a recovery.
    parent = lab.status()["tasks"]["branches/loop"]["selected"]
    source = lab.root / "attempts" / parent / "result"
    source.rename(tmp / "offline")
    try:
        lab.run()
    except ValueError as exc:
        assert "changed evidence" in str(exc)
    else:
        raise AssertionError("published missing source")
    wait = lab.status()["tasks"]["branches/valve"]
    assert wait["state"] == "blocked" and wait["attempts"] == task["attempts"]
    (tmp / "offline").rename(source)
    after = lab.run()["tasks"]["branches/valve"]
    assert after["state"] == "completed" and after["attempts"][0]["recoveries"] == 1
    assert all(file_id(p) == h for p, h in existing.items())
    assert (
        lab.inspect("branches/valve")["attempts"][0]["report"]["contrasts"]["fast/tank"][
            "first_difference"
        ]
        == 10
    )


with TemporaryDirectory() as d:
    tmp = Path(d)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/open-water"
    path = base / "branches.json"
    recovery(tmp, path)
    cancelled = tmp / "cancelled"
    project("submit", cancelled, path)
    project("cancel", cancelled, "branches/loop")
    snapshot = project("run", cancelled, code=1)
    assert snapshot["blocked_runs"] == 6
    for key in ("branches/valve", "branches/rain"):
        row = snapshot["tasks"][key]
        assert row["state"] == "blocked" and row["attempts"] == []
        assert row["waiting_for"] == ["branches/loop"]
        assert row["blocked_arms"] == ["control", "sham", "treatment"]
    root = tmp / "study"
    valve = base / "valve-fork.json"
    spec = json.loads(valve.read_text())
    for change, message in [
        ({"step": 4}, "recorded checkpoint"),
        ({"tick": 7}, "local update"),
        ({"edit": {"node": "fast", "action": "toggle"}}, "nested action"),
        ({"edit": {"flow": "rain", "amount": "1"}}, "scheduled amount"),
        ({"outcomes": ["fast/tank"] * 2}, "fork outcomes"),
        ({"outcomes": ["source/enabled"]}, "fork outcomes"),
    ]:
        valve.write_text(json.dumps(dict(spec, **change)))
        assert message in project("plan", path, code=2)
    valve.write_text(json.dumps(spec))
    project("submit", root, path)
    valve.unlink()
    tasks = project("run", root)["tasks"]
    parent = report("branches/loop")
    initial = next(c for c in parent["checkpoints"] if c["step"] == 5)
    for name in ("valve", "rain"):
        key = "branches/" + name
        fork = report(key)
        assert fork["restore"] == initial
        assert fork["completed"] == 3 and fork["failed"] == 0
        assert {c["sha256"] for c in fork["checkpoints"] if c["step"] == 5} == {initial["sha256"]}
        assert len({r["run_id"] for r in fork["runs"]}) == 3
        assert [r["arm"] for r in fork["runs"]] == ["control", "sham", "treatment"]
        control, sham, treatment = fork["runs"]
        assert control["exchanges"] == parent["runs"][0]["exchanges"][5:]
        index = fork["branch"]["tick"] - 6
        assert treatment["exchanges"][:index] == control["exchanges"][:index]
        receipt = sham["exchanges"][index].pop("probe")
        assert receipt["applied"] is False
        assert treatment["exchanges"][index]["probe"] == dict(receipt, applied=True)
        assert sham["exchanges"] == control["exchanges"]
        for r in fork["runs"]:
            assert r["budgets"]["rain"]["start"] == "4"
            assert r["balance"]["water"]["residual"] == "0"
        effects = fork["contrasts"]
        for tank in ("fast/tank", "slow/tank"):
            assert effects[tank]["treatment_minus_control"] == ["0"] + [
                str(Fraction(t["ports"][tank]) - Fraction(c["ports"][tank]))
                for t, c in zip(treatment["exchanges"], control["exchanges"])
            ]
        if name == "valve":
            assert effects["fast/tank"]["first_difference"] == 10
            assert effects["slow/tank"]["first_difference"] == 15
            assert effects["fast/tank"]["final"] == {
                "control": "13/2",
                "sham": "13/2",
                "treatment": "9/2",
            }
            assert effects["slow/tank"]["final"]["treatment"] == "9/2"
            assert treatment["exchanges"][0]["signals"] == control["exchanges"][0]["signals"]
            assert not treatment["exchanges"][1]["signals"]["fast/enabled"]
        else:
            assert effects["source/reserve"]["treatment_minus_control"] == ["0", "0"] + ["-1"] * 10
            assert effects["fast/tank"]["first_difference"] is None
            assert effects["slow/tank"]["first_difference"] is None
            assert treatment["budgets"]["rain"]["end"] == "9"

    # Follow up on a prior batch. A larger pulse must still obey the original budget.
    doc = json.loads(path.read_text())
    doc.update(name="fail", extensions=[], tasks=[])
    for key, tick, amount in [("over", 7, "10"), ("closed", 9, "1")]:
        doc["tasks"].append(
            {"id": key, "kind": "fork", "source": "branches/loop", "plan": key + ".json"}
        )
        (base / (key + ".json")).write_text(
            json.dumps(dict(spec, tick=tick, edit={"flow": "rain", "amount": amount}))
        )
    path.write_text(json.dumps(doc))
    project("submit", root, path)
    failed = project("run", root, code=1)["tasks"]
    for key, reason, count in [
        ("fail/over", "flow budget exceeded", 1),
        ("fail/closed", "gate closed", 2),
    ]:
        attempt = failed[key]["attempts"][0]
        assert reason in attempt["reason"] and len(attempt["gaps"]) == count
        result = report(key)
        assert result["contrasts"] is None and result["failed"] == count
        assert result["runs"][2]["exchanges"] is None and len(result["runs"]) == 3
    assert report("branches/loop") == parent
    # Simulate a provider with hidden state. Both executions finish but
    # the sham and treatment compute different candidates for the same edit.
    other = tmp / "mismatch"
    original = json.loads((base / "project.json").read_text())
    original["tasks"][1] = {"id": "edit", "kind": "fork", "source": "loop", "plan": valve.name}
    path.write_text(json.dumps(original))
    valve.write_text(json.dumps(spec))
    code = base / "control.py"
    code.write_text(
        code.read_text()
        + f"""
from pathlib import Path
toggle=apply
def apply(world,tick,params):
    if tick==3:
        marker=Path({str(tmp / "seen")!r})
        if marker.exists():
            return world
        marker.touch()
    return toggle(world,tick,params)
"""
    )
    project("submit", other, path)
    bad = project("run", other, code=1)["tasks"]["plant/edit"]
    assert (
        bad.get("selected") is None
        and "unmatched intervention candidates" in bad["attempts"][0]["reason"]
    )
    mismatch = project("inspect", other, "plant/edit")["attempts"][0]["report"]
    assert mismatch["contrasts"] is None and mismatch["completed"] == 3
    shutil.rmtree(base)
    (root / "catalog.sqlite").unlink()
    project("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM contrasts").fetchone() == (8,)
        assert db.execute(
            "SELECT first_difference FROM contrasts WHERE attempt=? AND name='fast/tank'",
            (tasks["branches/valve"]["selected"],),
        ).fetchone() == (10,)
    artifact = root / "attempts" / tasks["branches/valve"]["selected"] / "result/sham/10.json"
    artifact.write_bytes(b"{}")
    assert "changed evidence" in project("inspect", root, "branches/valve", code=2)
