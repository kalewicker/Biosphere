"""SYS14 and SUB13. Interrupt a staged transfer or a checkpoint publication."""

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
    from runtime import composition, environment, plugin
    from runtime.project import Project

    publish, replace, sync = plugin.publish, Path.replace, os.fsync

    def stop():
        os.kill(os.getpid(), signal.SIGKILL)
        # The publishing thread may return from kill before the process
        # terminates. Never let it cross the boundary under test.
        while True:
            signal.pause()

    call = composition.call
    apply = environment.Node.apply

    def prepare(node, world, signals, changes):
        proposed = apply(node, world, signals, changes)
        assert node.key == "fast" and proposed["inlet"] == "3/2"
        assert changes["source/outlet"] == -3
        assert changes["fast/inlet"] == changes["slow/inlet"]
        stop()

    settle = environment.subworlds.settle

    def cancel(plugin, previous, tick, *args):
        staged, row = settle(plugin, previous, tick, *args)
        if tick == 7:
            assert "east" in previous["active"] and "east" not in staged["active"]
            assert len(previous["pending"]) == 2 and not staged["pending"]
            assert sum(e["action"] == "cancel" for e in row["events"]) == 2
            stop()
        return staged, row

    def segment(binary, task, request, lease=None):
        if request["last"] != {"half_share": 5, "half_cancel": 10}.get(phase):
            return call(binary, task, request, lease)
        # Execute this interval in the disposable coordinator so one SIGKILL
        # takes down both parties while the first credit is still tentative.
        injection = (
            patch.object(environment.Node, "apply", prepare)
            if phase == "half_share"
            else patch.object(environment.subworlds, "settle", cancel)
        )
        with injection:
            return environment.run(
                {
                    "plugin": task["plugin"],
                    "paths": task["engine"],
                    "binary": str(binary),
                    "request": request,
                    "lease": lease,
                }
            )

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
        patch.object(composition, "call", segment),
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
    run = read(folder / "outcome.json")["runs"][0]
    series = run["series"]
    rows = [
        (e["tick"], r["source"], r["target"], r["unit"], r["requested"], r["accepted"])
        for e in run["exchanges"]
        for r in e["transfers"]
    ]
    assert len(rows) == len({(r[0], r[2]) for r in rows}) == 32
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
        assert db.execute(
            "SELECT tick,source,target,unit,requested,accepted FROM transfers ORDER BY tick,target"
        ).fetchall() == sorted(rows, key=lambda r: (r[0], r[2]))
        observations = db.execute(
            "SELECT tick,name,value FROM measurements ORDER BY tick,name"
        ).fetchall()
        assert observations == sorted(
            (i, name, str(value))
            for name, values in series.items()
            for i, value in enumerate(values)
        )
    return state, series, run["exchanges"]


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
    config["subworlds"] = read(recipe.with_name("subworlds.json"))["subworlds"]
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
    first = expected[2][0]["transfers"]
    assert [(row["source"], row["target"], row["requested"], row["accepted"]) for row in first] == [
        ("source/outlet", target + "/inlet", "2", "3/2") for target in ("fast", "slow")
    ]
    for phase in (
        "half_share",
        "half_cancel",
        "staged",
        "renamed",
        "durable",
        "catalog_before",
        "catalog_after",
    ):
        root = tmp / phase
        project("submit", root, manifest)
        result = subprocess.run(
            ["python3", "-I", "-B", __file__, CLI, root, phase], timeout=45, check=False
        )
        assert result.returncode == -signal.SIGKILL
        (output,) = (root / "attempts").glob("*/result")
        assert (output / "10.json").exists() == (
            phase not in ("half_share", "half_cancel", "staged")
        ), (
            phase,
            list(output.iterdir()),
        )
        if phase == "half_cancel":
            assert len(read(output / "5.json")["body"]["state"]["subworlds"]["pending"]) == 3
        if phase == "staged":
            assert read(output / "10.tmp")["body"]["step"] == 10
        pinned = {p: p.read_bytes() for p in output.glob("[0-9]*.json")}
        if phase == "half_share":
            assert {path.name for path in pinned} == {"0.json"}
            assert not (output / "5.tmp").exists()
        project("resume", root)
        assert all(p.read_bytes() == content for p, content in pinned.items())
        assert inspect(root) == expected
        project("reindex", root)
        assert inspect(root) == expected
