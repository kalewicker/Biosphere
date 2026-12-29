"""Exercise the installed scheduler, live native solvers and optional Studio UI."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def wait(fn):
    deadline = time.monotonic() + 9
    while time.monotonic() < deadline:
        if app:
            app.processEvents()
        result = fn()
        if result:
            return result
        time.sleep(0.02)
    raise AssertionError(fn)


def cli(*args):
    return json.loads(subprocess.check_output([binary / "biosphere", *args], timeout=15))


def rejected(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("unexpected command acceptance")


def records(root):
    rows = lib.streams(lib.remember(root))
    return {r["run"]: (r["points"], r["frames"]) for r in rows}


def create(root, slug):
    if backend == "cpu":
        return cli("gallery", "create", slug, root)
    from runtime.gallery import BUNDLE
    from runtime.studio import queue_example

    recipe = tmp / (slug + ".yaml")
    recipe.write_text(
        (BUNDLE / slug / "study.yaml").read_text().replace("backend: cpu", "backend: " + backend)
    )
    plan = queue_example(binary, root, recipe)
    assert plan["tasks"]["studio/model"]["backend"] == backend
    return plan


def exercise(slug):
    base, root = tmp / (slug + "-baseline"), tmp / slug
    create(base, slug)
    cli("project", "run", base)
    expected = records(base)
    assert not list(base.rglob("controls.json"))
    create(root, slug)
    entry = lib.remember(root)
    proc = subprocess.Popen(
        [binary / "biosphere", "project", "run", root, "--interactive"], stdout=subprocess.PIPE
    )
    try:

        def active():
            for row in lib.streams(lib.refresh(entry)):
                if row["worker"] not in seen and controls.status(entry, row):
                    return row
            return None

        seen = set()
        prior = None
        for index in range(len(expected)):
            row = wait(active)
            seen.add(row["worker"])

            def read(row=row):
                return controls.status(entry, row)

            start = read()
            assert start["state"] == "paused" and start["tick"] == start["revision"] == 0
            frame = controls.preview(entry, row, start)
            assert frame.tick == 0
            if prior:
                rejected(lambda row=row, prior=prior: controls.send(entry, row, prior, "step"))
                assert read() == start
            prior = start
            if app and not index:
                desktop(entry, row)
                continue
            if slug == "competition":
                assert frame.edges[0] == (10, 0, 1, 2)
                controls.send(entry, row, start, "step")
                continue
            if slug == "pulse":
                assert frame.pick(4, 3) == (4, 3, (0.5, 0.25))
            else:
                assert frame.pick(1, 0) == (1, 0, (1,))
            if index:
                listing = cli("project", "controls", root, "--worker", row["worker"])
                assert listing == [start]
                request = cli(
                    "project",
                    "controls",
                    root,
                    "--action",
                    "step",
                    "--worker",
                    row["worker"],
                    "--revision",
                    "0",
                    "--tick",
                    "0",
                )
            else:
                request = controls.send(entry, row, start, "step")
            wait(lambda: read()["revision"] == 1)
            assert controls.send(entry, row, start, "step", request["id"]) == request
            after = read()
            assert after["last"]["effective"] == after["tick"] == 1
            assert after["state"] == "paused"
            assert controls.preview(entry, row, after).tick == 1
            rejected(lambda row=row, start=start: controls.send(entry, row, start, "step"))
            rejected(
                lambda row=row, after=after, request=request: controls.send(
                    entry, row, after, "step", request["id"]
                )
            )
            assert read() == after
            controls.send(entry, row, after, "pace")
            wait(lambda: read()["tick"] >= 2)
            paced = read()
            wait(lambda paced=paced: read()["tick"] > paced["tick"])
            controls.send(entry, row, paced, "pause")
            wait(lambda: read()["revision"] == 3)
            paused = read()
            assert paused["state"] == "paused" and paused["tick"] > paced["tick"]
            assert paused["last"]["requested"] == paced["tick"]
            assert paused["last"]["effective"] == paused["tick"]
            controls.send(entry, row, paused, "resume")
        stdout = proc.communicate(timeout=10)[0]
        assert proc.returncode == 0, stdout[-1000:]
        assert records(root) == expected
        if backend == "cpu":
            assert cli("gallery", "verify", root)["passed"]
        else:
            task = cli("project", "inspect", root, "studio/model")
            assert task["attempts"][0]["report"]["backend"] == backend
        receipts = cli("project", "controls", root)
        assert len(receipts) == len(expected)
        assert {r["target"]["worker"] for r in receipts} == seen
        for r in receipts:
            assert r["state"] == "sealed" and r["commands"][0]["effective"] == 1
            assert [c["revision"] for c in r["commands"]] == list(range(len(r["commands"])))
        cli("project", "reindex", root)
        assert cli("project", "controls", root) == receipts
        assert not list(root.rglob("preview"))
    finally:
        if proc.poll() is None:
            for row in lib.streams(lib.refresh(entry)):
                view = controls.status(entry, row)
                if view and view["state"] in ("paused", "paced") and "pending" not in view:
                    controls.send(entry, row, view, "resume")
            proc.wait(timeout=130)


def exact_graph():
    import struct

    from runtime.frames import decode

    edges = [(i, i, 5, 5) for i in range(25)]
    raw = struct.pack("<8s5I", b"BSHGRF01", 0, 0, 25, 0, len(edges)) + b"".join(
        struct.pack("<4I", *e) for e in edges
    )
    frame = decode("hypergraph", raw, 0, 17)
    i = next(e[0] for e in edges if e not in frame.edges)
    assert f"({i}, 5, 5)" in frame.inspect(f"edge {i}")
    assert "51 incidences" in frame.inspect("node 5")
    rejected(lambda: frame.inspect("edge 26"))


def simultaneous():
    """A delayed acknowledgment on one stream cannot retarget another or a fork."""
    root = tmp / "parallel"
    assets = prefix / "share/biosphere/examples"
    manifest = tmp / "pair.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "name": "pair",
                "limits": {"slots": 2, "host_mib": 1024, "device_mib": 0, "disk_mib": 512},
                "tasks": [
                    {"id": "life", "kind": "study", "recipe": str(assets / "life.yaml")},
                    {"id": "field", "kind": "study", "recipe": str(assets / "gray-scott.yaml")},
                    {
                        "id": "fork",
                        "kind": "fork",
                        "source": "life",
                        "plan": str(assets / "life-fork.json"),
                    },
                ],
            }
        )
    )
    cli("project", "submit", root, manifest)
    entry = lib.remember(root)
    proc = subprocess.Popen(
        [binary / "biosphere", "project", "run", root, "--interactive"], stdout=subprocess.PIPE
    )

    def active():
        return [r for r in lib.streams(lib.refresh(entry)) if controls.status(entry, r)]

    def pair():
        rows = active()
        return sorted(rows, key=lambda r: r["profile"]) if len(rows) == 2 else None

    field, life = wait(pair)
    initial = controls.status(entry, field)
    controls.send(entry, life, controls.status(entry, life), "pace")
    wait(lambda: controls.status(entry, life)["tick"] >= 1)
    old = controls.status(entry, life)
    request = controls.send(entry, life, old, "pause")
    rejected(lambda: controls.send(entry, field, old, "step"))
    assert controls.status(entry, field) == initial
    wait(lambda: controls.status(entry, life)["last"]["id"] == request["id"])
    assert controls.status(entry, field) == initial
    controls.send(entry, field, initial, "resume")
    controls.send(entry, life, controls.status(entry, life), "resume")
    seen = {life["worker"], field["worker"]}
    roles = set()
    for _ in range(4):
        row = wait(lambda: next((r for r in active() if r["worker"] not in seen), None))
        seen.add(row["worker"])
        state = controls.status(entry, row)
        if row["task"] == "pair/fork":
            assert state["tick"] == 12 and state["target"]["branch"] == row["treatment"]
            roles.add(row["treatment"])
        controls.send(entry, row, state, "resume")
    stdout = proc.communicate(timeout=10)[0]
    assert proc.returncode == 0, stdout[-1024:]
    assert roles == {"control", "sham", "intervention"}
    assert len(cli("project", "controls", root)) == 6
    ledger = next(root.rglob("controls.json"))
    ledger.write_text("{}")
    result = subprocess.run(
        [binary / "biosphere", "project", "controls", root], capture_output=True, check=False
    )
    assert result.returncode == 2 and b"changed evidence" in result.stderr, result.stderr


def desktop(entry, row):
    from unittest.mock import patch

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from runtime.laboratory import Laboratory

    lab = Laboratory(lib, entry, row)
    lab.show()
    wait(lambda: lab.worker.preview_hash and lab.worker.actions["step"].isEnabled())
    lab.worker.rate.setCurrentIndex(2)
    QTest.keyClick(lab, Qt.Key_Period)
    assert not lab.worker.actions["step"].isEnabled()
    wait(lambda: lab.canvas.frame and lab.canvas.frame.tick == 1)
    assert "Effective 1" in lab.worker.note.text()
    with (
        patch.object(QInputDialog, "getText", return_value=("1, 0", True)),
        patch.object(QMessageBox, "information") as shown,
    ):
        lab.inspect()
        assert "Boundary 1" in shown.call_args.args[1] and "Alive 0" in shown.call_args.args[2]
    lab.follow.setChecked(False)
    wait(lambda: lab.loaded == 0)
    assert not lab.worker.actions["step"].isEnabled()
    lab.close()
    app.processEvents()
    other = Laboratory(lib, entry, row)
    other.show()
    wait(lambda: other.worker.preview_hash and other.canvas.frame.tick == 1)
    other.worker.rate.setCurrentIndex(2)
    QTest.keyClick(other, Qt.Key_Space)
    wait(lambda: other.worker.view and other.worker.view["tick"] >= 3)
    assert other.canvas.frame.tick < other.worker.view["tick"]
    other.worker.actions["pause"].click()
    wait(
        lambda: (
            other.worker.view["state"] == "paused"
            and other.canvas.frame.tick == other.worker.view["tick"]
        )
    )
    if os.getenv("UI05_CAPTURE"):
        assert other.grab().save(os.environ["UI05_CAPTURE"])
    other.worker.actions["resume"].click()
    wait(lambda: other.row["sealed"])
    assert not other.worker.actions["step"].isEnabled()
    other.close()
    app.processEvents()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    supplied = Path(sys.argv[1]).resolve()
    prefix = supplied.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", prefix],
            stdout=subprocess.DEVNULL,
            check=True,
        )
    binary = prefix / "bin"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import controls
    from runtime.studio import Library

    lib = Library(tmp / "library", binary)
    app = None
    backend = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "--qt" else "cpu"
    if "--qt" in sys.argv:
        from PySide6.QtWidgets import QApplication

        app = QApplication([])
    for name in ["boundary"] if app else ["boundary", "pulse", "competition"]:
        exercise(name)
    if not app and backend == "cpu":
        exact_graph()
        simultaneous()
