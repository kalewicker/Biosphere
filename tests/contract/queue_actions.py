"""Installed queue controls, journal races, sorted selections and live workers."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def wait(fn):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if app:
            app.processEvents()
        value = fn()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError(fn)


def rejected(fn):
    head = project.status()["head"]
    try:
        fn()
    except ValueError:
        assert project.status()["head"] == head
        return
    raise AssertionError("Invalid batch accepted")


def select(keys):
    from PySide6.QtCore import QItemSelectionModel, Qt

    selection = window.table.selectionModel()
    selection.clearSelection()
    for i in range(window.proxy.rowCount()):
        idx = window.proxy.index(i, 0)
        if idx.data() in keys:
            selection.select(idx, QItemSelectionModel.Select | QItemSelectionModel.Rows)
    window.table.sortByColumn(0, Qt.DescendingOrder)
    assert {r["task"] for r in window.selected()} == set(keys)


def confirm():
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QMessageBox

    window.table.sortByColumn(0, Qt.AscendingOrder)
    window.table.clearSelection()
    dialog = app.activeModalWidget()
    QTimer.singleShot(1500, dialog.reject)
    dialog.button(QMessageBox.Yes).click()


def perform(action, keys):
    if app:
        from PySide6.QtCore import QTimer

        wait(lambda: window.valid)
        select(keys)
        if action in ("retry", "cancel"):
            QTimer.singleShot(15, confirm)
        assert window.buttons[action].isEnabled(), action
        window.buttons[action].click()
        wait(lambda: window.valid)
        assert "committed" in window.receipt, window.receipt
    else:
        jobs = snapshot()
        queue_view.issue(lib, entry, action, [jobs[k] for k in keys], False)


def snapshot():
    return {r["task"]: r for r in queue_view.snapshot(lib, entry)["rows"]}


def test():
    held = ["batch/a", "batch/c"]
    old = snapshot()
    perform("hold", held)
    assert not project.status()["paused"]
    assert {k for k, r in snapshot().items() if r["state"] == "held"} == set(held)
    if app:
        assert {r["task"] for r in window.selected()} == set(held)
        offline = tmp / "offline"
        root.rename(offline)
        try:
            wait(lambda: "Disconnected" in window.health.text())
            assert not window.buttons["release"].isEnabled()
            assert {r["task"] for r in window.selected()} == set(held)
        finally:
            offline.rename(root)
        wait(lambda: window.valid)
        window.filter.setText("batch/a")
        assert not window.selected() and window.proxy.rowCount() == 1
        window.filter.clear()
    stale = [old["batch/b"]["target"], old["batch/a"]["target"]]
    rejected(lambda: project.control_batch(entry["id"], "cancel", stale))
    rejected(lambda: project.control_batch("different", "cancel", stale[:1]))
    rejected(lambda: project.control_batch(entry["id"], "cancel", stale[:1] * 2))
    project.archive()
    rejected(lambda: project.control_batch(entry["id"], "cancel", stale[:1]))
    project.archive(False)
    perform("release", held)
    rejected(lambda: project.control_batch(entry["id"], "cancel", stale))
    perform("hold", held)
    perform("cancel", ["batch/d", "batch/e"])
    engine.write_bytes(b"changed")
    rows = project.run()["tasks"]
    assert rows["batch/b"]["state"] == "completed"
    assert all(rows[k]["state"] == "held" and not rows[k]["attempts"] for k in held)
    assert all(rows["batch/" + k]["state"] == "cancelled" for k in "de")
    failed = ["batch/" + k for k in "xyz"]
    assert all(rows[k]["state"] == "failed" for k in failed)
    shutil.copy(prefix / "libexec/biosphere/seed-square", engine)
    if app:
        wait(lambda: window.valid and any(r["state"] == "failed" for r in window.jobs.rows))
        select(failed[::2])
        if os.getenv("UI09_CAPTURE"):
            assert window.grab().save(os.environ["UI09_CAPTURE"])
    previous = snapshot()
    perform("retry", failed[::2])
    assert snapshot()["batch/y"]["state"] == "failed"
    rejected(
        lambda: project.control_batch(entry["id"], "retry", [previous[k]["target"] for k in failed])
    )
    rows = project.run()["tasks"]
    for k in failed[::2]:
        assert [a["state"] for a in rows[k]["attempts"]] == ["failed", "completed"]
    assert len(rows["batch/y"]["attempts"]) == 1
    assert project.report(rebuild=True)["tasks"]["batch/a"]["state"] == "held"
    if app:
        window.present(queue_view.snapshot(lib, entry))
    perform("release", held)
    live(held)


def live(keys):
    proc = subprocess.Popen(
        [binary / "biosphere", "project", "run", root, "--interactive"], stdout=subprocess.DEVNULL
    )
    try:

        def workers():
            return queue_view.snapshot(lib, entry, True)["rows"]

        rows = wait(lambda: r if len(r := workers()) == 2 else None)
        assert {r["task"] for r in rows} == set(keys)
        for row in rows:
            controls.send(entry, row["row"], row["target"], "pace")

        def paced():
            active = workers()
            if len(active) == 2 and all(r["state"] == "paced" for r in active):
                return active

        rows = wait(paced)
        if app:
            window.mode.setCurrentIndex(1)
            wait(lambda: window.valid and len(window.jobs.rows) == 2)
            select(keys)
            window.buttons["pause"].click()
        else:
            queue_view.issue(lib, entry, "pause", rows, True)

        def paused():
            active = workers()
            if len(active) == 2 and all(r["state"] == "paused" for r in active):
                return active

        rows = wait(paused)
        assert all(r["target"]["last"]["action"] == "pause" for r in rows)
        queue_view.issue(lib, entry, "resume", rows[:1], True)
        remaining = rows[1]["id"]
        wait(lambda: all(r["id"] != rows[0]["id"] for r in workers()))
        assert any(r["id"] == remaining and r["state"] == "paused" for r in workers())

        def drain():
            if proc.poll() is not None:
                return True
            batch = [r for r in workers() if r["state"] == "paused"]
            if batch:
                queue_view.issue(lib, entry, "resume", batch, True)

        wait(drain)
        assert proc.returncode == 1  # Deliberately cancelled and failed siblings remain.
        assert all(project.status()["tasks"][k]["state"] == "completed" for k in keys)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    supplied = Path(sys.argv[1]).resolve()
    prefix = supplied.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", prefix],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    binary = prefix / "bin"
    share = prefix / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from runtime import controls, queue_view
    from runtime.project import Project
    from runtime.studio import Library

    root = tmp / "project"
    lib = Library(tmp / "lib", binary)
    engine = tmp / "worker"
    shutil.copy(prefix / "libexec/biosphere/seed-square", engine)
    manifest = tmp / "project.json"
    tasks = [
        {"id": k, "kind": "study", "recipe": str(share / "examples/life.yaml")} for k in "abcde"
    ]
    tasks.extend(
        {
            "id": k,
            "kind": "study",
            "recipe": str(share / "examples/study.yaml"),
            "engine": str(engine),
            "max_attempts": 2,
        }
        for k in "xyz"
    )
    manifest.write_text(
        json.dumps(
            {
                "name": "batch",
                "version": 1,
                "tasks": tasks,
                "limits": {"slots": 2, "host_mib": 1024, "device_mib": 0, "disk_mib": 1024},
            }
        )
    )
    project = Project(root, binary)
    project.submit(manifest)
    entry = lib.remember(root)
    app = None
    if "--qt" in sys.argv:
        from PySide6.QtWidgets import QApplication

        from runtime.queue_window import QueueWindow

        app = QApplication([])
        window = QueueWindow(None, lib, entry)
        window.show()
    test()
    if app:
        window.close()
        app.processEvents()
