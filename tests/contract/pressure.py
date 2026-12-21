"""Admission, thresholds, immutable interruption and a separate, valid continuation."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

CLI = Path(sys.argv[1]).resolve()
EX = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0, policy=None):
    env = os.environ.copy()
    env.pop("BIOSPHERE_WRITER_POLICY", None)
    if policy is not None:
        env["BIOSPHERE_WRITER_POLICY"] = json.dumps(policy)
    p = subprocess.run(
        [CLI, *map(str, args)], env=env, timeout=30, capture_output=True, text=True, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-500:])
    return p.stderr if code == 2 else p.stdout


def summary(root):
    return json.loads((root / "reports/summary.json").read_bytes())


def planning(tmp):
    life, field, graph = [
        json.loads(call("plan", EX / file))["storage"]
        for file in ("life.yaml", "gray-scott.yaml", "hypergraph.yaml")
    ]
    assert field["snapshot_bytes_upper_bound"] == 17 * (36 + 8 * 63)
    assert life["projected_bytes"] > life["snapshot_bytes_upper_bound"]
    assert graph["decision_bytes_upper_bound"] > 0
    batch = json.loads((EX / "project.json").read_bytes())
    batch["tasks"] = [{"kind": "study", "recipe": str(EX / "gray-scott.yaml"), "id": "grid"}]
    batch["limits"]["disk_mib"] = 16
    recipe = tmp / "batch.json"
    recipe.write_text(json.dumps(batch))
    root = tmp / "project"
    assert json.loads(call("project", "submit", root, recipe))["budget_warning"]
    # Charge files already on disk even if they were not in the manifest.
    marker = root / "attempts" / "temporary"
    marker.parent.mkdir()
    marker.write_bytes(b"x" * 1024)
    assert "queue retained" in call("project", "run", root, code=2)
    assert json.loads(call("project", "status", root))["tasks"]["mixed/grid"]["attempts"] == []
    marker.unlink()
    call("project", "run", root)
    status = json.loads(call("project", "storage", root))
    assert (
        0 < status["used_bytes"] < status["budget_bytes"] and status["active_remaining_bytes"] == 0
    )
    big = tmp / "big.yaml"
    big.write_text(
        (EX / "gray-scott.yaml")
        .read_text()
        .replace("width: 9", "width: 512")
        .replace("height: 7", "height: 512")
    )
    batch["tasks"][0]["recipe"] = str(big)
    recipe.write_text(json.dumps(batch))
    assert "exceeds capacity" in call("project", "submit", tmp / "too-big", recipe, code=2)
    assert not (tmp / "too-big").exists()
    batch["limits"].update(disk_mib=128, warn_percent=10, protect_percent=25)
    batch["tasks"].append(
        {"kind": "restore", "source": "grid", "id": "continue", "step": "latest", "disk_mib": 120}
    )
    recipe.write_text(json.dumps(batch))
    assert "disk reservations" in call("project", "plan", recipe, code=2)
    batch["limits"]["disk_mib"] = 200
    recipe.write_text(json.dumps(batch))
    project = tmp / "limited"
    plan = json.loads(call("project", "plan", recipe))
    assert plan["tasks"][1]["storage"]["pinned_bytes"] == 36 + 512 * 512 * 8
    call("project", "submit", project, recipe)
    rows = json.loads(call("project", "run", project, code=1))["tasks"]
    first = rows["mixed/grid"]["attempts"][0]
    assert first["reason"] == "storage_pressure" and first["writer"]["warning"]
    assert first["gaps"][0]["valid"] is False and "selected" not in rows["mixed/grid"]
    assert rows["mixed/continue"]["state"] == "completed", rows
    with closing(sqlite3.connect(project / "catalog.sqlite")) as db:
        assert db.execute("select count(*) from gaps").fetchone() == (1,)
    call("project", "reindex", project)


def protect(tmp):
    for recipe, kind, limit in (
        ("life.yaml", "life", 20000),
        ("gray-scott.yaml", "field", 17000),
        ("growth.yaml", "hypergraph", 18000),
    ):
        root = tmp / kind
        call("run", EX / recipe, root, code=1, policy={"limit_bytes": limit})
        doc = summary(root)
        assert doc["failed"] == doc["planned"] and not doc["completed"]
        for a in doc["attempts"]:
            assert a["reason"] == "storage_pressure" and not a["selected"]
            assert a["writer"]["protective_stop"] and a["writer"]["warning"]
            assert (
                not a["observation_gap"]["valid"]
                and not (root / a["path"] / "output/result.json").exists()
            )
        if kind != "hypergraph":
            assert doc["checkpoints"][-1]["protective"] is True
        child = tmp / (kind + "-child")
        args = ["--edge-cap", 40] if kind == "hypergraph" else []
        call("restore", root, "latest", child, *args)
        assert (
            summary(child)["completed"] == doc["planned"] and summary(child)["restore"]["tick"] > 0
        )
        call("reindex", root, code=1)
        assert summary(root) == doc


if not __debug__:
    raise RuntimeError("assertions required")
with tempfile.TemporaryDirectory() as folder:
    protect(Path(folder))
    planning(Path(folder))
