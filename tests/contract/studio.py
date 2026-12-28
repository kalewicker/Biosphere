"""Exercise installed Studio across two client lifetimes and a single worker."""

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

ROOT = Path(__file__).resolve().parents[2]
os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def wait_for(fn):
    until = time.monotonic() + 12
    while time.monotonic() < until:
        result = fn()
        if result:
            return result
        time.sleep(0.03)
    raise AssertionError(fn)


def client(tmp, reopen):
    from runtime.studio import Library, observe

    lib = Library(tmp / "library", tmp / "bin")
    project = tmp / "project"
    if "--qt" in sys.argv:
        from runtime.studio_window import Home, W

        app = W.QApplication([])
        w = Home(lib, None if reopen else project)
        w.show()

        def update():
            app.processEvents()
            return w.cards

        wait_for(update)
        if reopen:
            assert not w.rows and w.attach_button.isEnabled()
            assert "Tick 4 / 4" in w.running.item(0).text()
            w.attach_button.click()
        wait_for(lambda: update() and w.rows)
        app.processEvents()
        row = w.rows[w.stream.currentIndex()]
        assert "available to schedule" in w.budget.text() and "used of" in w.space.text()
        if reopen:
            assert "First unseen   ·   Sample 2   ·   Tick 3   ·   Value 5" in w.catchup.text()
            assert "Tick 4 / 4" in w.catchup.text()
            if os.getenv("BIOSPHERE_STUDIO_CAPTURE"):
                assert w.grab().save(os.environ["BIOSPHERE_STUDIO_CAPTURE"])
        w.close()
    else:
        if not reopen:
            lib.remember(project)
        uid = lib.recents()[0]["id"]
        cards, rows = observe(lib, uid)
        assert cards[0]["view"]["storage"]["budget_bytes"] == 512 * 1024**2
        (row,) = rows
        lib.acknowledge(row)
    print(json.dumps(row))


def launch_example(tmp):
    from unittest.mock import patch

    from runtime.studio import Library
    from runtime.studio_window import Home, W

    app = W.QApplication([])
    w = Home(Library(tmp / "library", tmp / "bin"))
    w.show()
    w.destination = lambda title: tmp / "life"
    w.example("life.yaml")

    def queued():
        app.processEvents()
        return w.current()

    entry = wait_for(queued)
    assert entry["view"]["jobs"][0]["state"] == "queued"
    with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.Yes):
        w.action(entry, "Run queued tasks")
    w.close()


def exercise(tmp):
    from runtime.studio import Library, observe, queue_example, snapshot

    binary = tmp / "bin"
    cli = binary / "biosphere"
    assert b"--library" in subprocess.check_output([cli, "studio", "--help"])
    lib = Library(tmp / "library", binary)
    project = tmp / "project"
    study = tmp / "worker.yaml"
    study.write_text(
        (ROOT / "examples/live/walk.yaml")
        .read_text()
        .replace("steps: 20", "fault: reconnect")
        .replace("wall_seconds: 15", "wall_seconds: 50")
    )
    queue_example(binary, project, study, ROOT / "tests/fixtures/live_worker.py")
    run = [cli, "project", "run"]
    worker = subprocess.Popen([*run, project], stdout=subprocess.DEVNULL)

    def read_client(phase):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-I", "-B", __file__, tmp, phase, *sys.argv[2:]], timeout=20
            )
        )

    def published(n):
        assert worker.poll() is None
        rows = lib.streams(snapshot(project))
        return rows and len(rows[0]["points"]) == n

    try:
        out = wait_for(
            lambda: next(project.glob("attempts/*/result/runs/*/attempts/1/output"), None)
        )
        wait_for(lambda: published(1))
        before = snapshot(project)
        first = read_client("open")
        assert first["seen"] == 0 and len(first["points"]) == 1
        (out / "second").touch()
        wait_for(lambda: published(3))
        with closing(sqlite3.connect(project / "journal.sqlite")) as db:
            db.execute("BEGIN IMMEDIATE")
            cards, rows = observe(lib, None)
            assert not rows and cards[0]["view"]["jobs"][0]["latest"]["tick"] == 4
            second = read_client("reopen")
        assert first["stream"] == second["stream"] and not second["sealed"]
        assert second["seen"] == 1 and second["points"][1]["tick"] == 3
        lib.acknowledge(first)
        assert lib.streams(snapshot(project))[0]["seen"] == 3
        try:
            lib.acknowledge({**second, "points": list(reversed(second["points"]))})
        except ValueError as e:
            assert "prefix" in str(e)
        else:
            raise AssertionError("rewritten history")
        wait_for(lambda: snapshot(project)["heartbeat"] > before["heartbeat"])
        assert worker.poll() is None and snapshot(project)["head"] == before["head"]
    finally:
        for path in project.glob("attempts/*/result/runs/*/attempts/1/output"):
            (path / "second").touch()
            (path / "release").touch()
        worker.wait(timeout=15)
    assert worker.returncode == 0 and lib.streams(snapshot(project))[0]["sealed"]
    (entry,) = lib.recents()
    lib.note(entry["id"], "local")
    copy = tmp / "copy"
    shutil.copytree(project, copy)
    try:
        lib.remember(copy)
    except ValueError as e:
        assert "collision" in str(e)
    else:
        raise AssertionError("aliased project")
    moved = project.rename(tmp / "moved")
    lib.remember(moved, entry["id"])
    (entry,) = lib.recents()
    assert entry["note"] == "local"
    p = lib.project(entry)
    p.duplicate(tmp / "duplicate")
    assert lib.remember(tmp / "duplicate")["id"] != entry["id"]
    assert lib.archive_counts(entry)[0] == 1
    p.archive()
    assert lib.refresh(entry)["archived"]
    p.archive(False)
    for name, count in (("life", 49), ("gray-scott", 17), ("hypergraph", 2)):
        dest = tmp / name
        if name == "life" and "--qt" in sys.argv:
            subprocess.run(
                [sys.executable, "-I", "-B", __file__, tmp, "launch"], check=True, timeout=20
            )
            wait_for(
                lambda dest=dest: (
                    (dest / "catalog.sqlite").exists()
                    and snapshot(dest)["jobs"][0]["state"] == "completed"
                )
            )
        else:
            queue_example(binary, dest, tmp / "share/biosphere/examples" / (name + ".yaml"))
            subprocess.run([*run, dest], check=True, stdout=subprocess.DEVNULL, timeout=20)
        rows = lib.streams(lib.remember(dest))
        assert rows and all(r["sealed"] and len(r["points"]) == count for r in rows), (
            name,
            [len(r["points"]) for r in rows],
        )


if sys.argv[2:3] in (["open"], ["reopen"], ["launch"]):
    folder = Path(sys.argv[1])
    sys.path.insert(0, str(folder / "share/biosphere/project-runtime"))
    if sys.argv[2] == "launch":
        launch_example(folder)
    else:
        client(folder, sys.argv[2] == "reopen")
else:
    with TemporaryDirectory() as prefix:
        binary = Path(sys.argv[1]).resolve().parent
        if (binary.parent / "share/biosphere/project-runtime").is_dir():
            for name in ("bin", "share"):
                shutil.copytree(binary.parent / name, Path(prefix) / name)
        else:
            subprocess.run(
                ["cmake", "--install", binary, "--prefix", prefix],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        sys.path.insert(0, str(Path(prefix) / "share/biosphere/project-runtime"))
        exercise(Path(prefix))
