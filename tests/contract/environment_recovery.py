"""SYS14. Interrupt SYS09 environment publication without adding production fault switches."""

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CLI = Path(sys.argv[1]).resolve()
TEMPLATES = Path(__file__).resolve().parents[2] / "sdk/templates"


def read(path):
    return json.loads(path.read_bytes())


def interrupt(root, phase):
    sys.path.insert(0, str(CLI.parent / "project-runtime"))
    from runtime import plugin
    from runtime.project import Project

    publish, replace, sync = plugin.publish, Path.replace, os.fsync

    def stop():
        os.kill(os.getpid(), signal.SIGKILL)
        # The publishing thread may return from kill before the process
        # terminates. Never let it cross the boundary under test.
        while True:
            signal.pause()

    def sync_checkpoint(fd):
        sync(fd)
        if phase == "staged":
            stop()

    def publish_checkpoint(path, value):
        if path.name != "10.json":
            return publish(path, value)
        with patch.object(os, "fsync", sync_checkpoint):
            publish(path, value)
        if phase == "durable":
            stop()

    def promote(path, destination):
        target = Path(destination)
        if phase == "catalog_before" and target == root / "catalog.sqlite":
            stop()
        result = replace(path, destination)
        if phase == "renamed" and target.name == "10.json":
            stop()
        if phase == "catalog_after" and target == root / "catalog.sqlite":
            stop()
        return result

    with (
        patch.object(plugin, "publish", publish_checkpoint),
        patch.object(Path, "replace", promote),
    ):
        result = Project(root, CLI.parent).run()
    raise AssertionError((phase, str(result["tasks"]["plant/loop"]["attempts"])[0:600]))


def project(*args):
    result = subprocess.run([CLI, "project", *args], capture_output=True, timeout=45, check=False)
    assert not result.returncode, (args, result.stderr[-400:], result.stdout[-400:])
    return json.loads(result.stdout)


def inspect(root):
    (folder,) = (root / "attempts").glob("*/result")
    state = read(folder / "16.json")["body"]["state"]
    series = read(folder / "outcome.json")["runs"][0]["series"]
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT head FROM snapshot").fetchone() == (
            read(root / "reports/summary.json")["head"],
        )
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (1,)
        assert db.execute("SELECT step FROM checkpoints ORDER BY step").fetchall() == [
            (0,),
            (5,),
            (10,),
            (15,),
            (16,),
        ]
        assert db.execute("SELECT tick FROM exchanges ORDER BY tick").fetchall() == [
            (i,) for i in range(1, 17)
        ]
        observations = db.execute(
            "SELECT tick,name,value FROM measurements ORDER BY tick,name"
        ).fetchall()
        assert observations == sorted(
            (i, name, str(value))
            for name, values in series.items()
            for i, value in enumerate(values)
        )
    return state, series, read(folder / "outcome.json")["runs"][0]["exchanges"]


if len(sys.argv) > 2:
    interrupt(Path(sys.argv[2]).resolve(), sys.argv[3])

with TemporaryDirectory() as folder:
    tmp = Path(folder)
    for name in ("open-water", "environment"):
        shutil.copytree(TEMPLATES / name, tmp / name)
    manifest = tmp / "open-water/project.json"
    doc = read(manifest)
    doc["tasks"] = doc["tasks"][:1]
    manifest.write_text(json.dumps(doc))
    recipe = manifest.with_name("recipe.json")
    config = read(recipe)
    config["parameter_edits"] = {
        "seed": 17,
        "commands": [
            {"tick": tick, "node": "fast", "parameter": "rate", "choices": [1, 2, 3]}
            for tick in (3, 6, 9, 12)
        ],
    }
    recipe.write_text(json.dumps(config))
    clean = tmp / "control"
    project("submit", clean, manifest)
    project("run", clean)
    expected = inspect(clean)
    for phase in ("staged", "renamed", "durable", "catalog_before", "catalog_after"):
        root = tmp / phase
        project("submit", root, manifest)
        result = subprocess.run(
            ["python3", "-I", "-B", __file__, CLI, root, phase], timeout=45, check=False
        )
        assert result.returncode == -signal.SIGKILL
        (output,) = (root / "attempts").glob("*/result")
        assert (output / "10.json").exists() == (phase != "staged"), (phase, list(output.iterdir()))
        if phase == "staged":
            assert read(output / "10.tmp")["body"]["step"] == 10
        pinned = {p: p.read_bytes() for p in output.glob("[0-9]*.json")}
        project("resume", root)
        assert all(p.read_bytes() == content for p, content in pinned.items())
        assert inspect(root) == expected
        project("reindex", root)
        assert inspect(root) == expected
