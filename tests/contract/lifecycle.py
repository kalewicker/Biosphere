"""SYS03. Exercise the public CLI in fresh processes and reopen without the source."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime.project import Project

CLI = Path(sys.argv[1]).resolve()


def call(*args, fail=False):
    p = subprocess.run(
        [CLI, "project", *args], capture_output=True, text=True, timeout=30, check=False
    )
    assert p.returncode == (2 if fail else 0), (args, p.stderr, p.stdout)
    return p.stderr if fail else json.loads(p.stdout)


with TemporaryDirectory() as tmp:
    base = Path(tmp)
    root = base / "lab"
    copy = base / "clone"
    original = call("create", root, "--name", "First lab")
    assert call("open", root) == original and not call("status", root)["tasks"]
    assert not original["source"] and not original["archived"]
    call("create", root, fail=True)
    call("rename", root, "  ", fail=True)
    assert call("open", root) == original
    plan = json.loads((ROOT / "examples/project.json").read_bytes())
    plan["tasks"] = [{"id": "life", "kind": "study", "recipe": str(ROOT / "examples/life.yaml")}]
    manifest = base / "project.json"
    manifest.write_text(json.dumps(plan))
    submitted = call("submit", root, manifest)
    pending = base / "pending"
    queued = call("duplicate", root, pending)
    assert queued["id"] != original["id"] and call("status", pending) == submitted
    call("pause", pending)
    assert not call("status", root)["paused"]
    call("run", root)
    state = call("status", root)
    key = next(iter(state["tasks"]))
    evidence = call("inspect", root, key)
    assert evidence["state"] == "completed"
    assert call("rename", root, "Lab α")["id"] == original["id"]
    archived = call("archive", root)
    assert archived["archived"] and archived["name"] == "Lab α"
    assert call("open", root) == archived and call("status", root) == state
    assert archived["head"] == state["head"]
    assert not call("unarchive", root)["archived"]
    call("duplicate", root, root / "nested", fail=True)
    call("duplicate", root, pending, fail=True)
    with Project(root, CLI.parent).lease():
        assert "active" in call("duplicate", root, copy, fail=True)
    assert not copy.exists()

    # Legacy journals lack the metadata table. Preserve the event chain on adoption.
    with closing(sqlite3.connect(root / "journal.sqlite")) as db, db:
        db.execute("DROP TABLE project_identity")
    legacy = call("open", root)
    assert legacy["head"] == state["head"] and call("open", root) == legacy
    link = root / "unexpected-link"
    link.symlink_to(manifest)
    assert "symbolic link" in call("duplicate", root, copy, fail=True)
    link.unlink()
    assert not copy.exists()
    clone = call("duplicate", root, copy, "--name", "Independent copy")
    assert clone["source"] == {"id": legacy["id"], "head": state["head"]}
    assert clone["id"] != legacy["id"] and clone["head"] == state["head"]
    assert call("open", root) == legacy
    root.rename(base / "moved")
    moved = base / "new path"
    copy.rename(moved)
    assert call("open", moved) == clone
    assert call("inspect", moved, key) == evidence
    assert call("reindex", moved)["head"] == state["head"]
    assert call("status", moved) == state
    assert call("open", base / "moved") == legacy

    # Refuse a corrupt result and leave neither destination nor staging tree.
    report = moved / evidence["attempts"][0]["path"] / "result/reports/summary.json"
    report.write_bytes(report.read_bytes() + b" ")
    assert "changed report" in call("duplicate", moved, copy, fail=True)
    assert not copy.exists() and not list(base.glob(".biosphere-copy-*"))
    assert call("inspect", base / "moved", key) == evidence
