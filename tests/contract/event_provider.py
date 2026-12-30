"""SUB16. A separately installed event-only engine, queue controls and timeline."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, *args], capture_output=True, check=False, timeout=30, cwd=tmp)
    assert p.returncode == code, (args, p.stderr, p.stdout[-300:])
    return p.stderr.decode() if code == 2 else json.loads(p.stdout)


def project(*args, code=0):
    return call("project", *args, code=code)


def timeline(task):
    row = next(r for r in queue_view.snapshot(lib, entry)["rows"] if r["task"] == task)
    data = queue_view.snapshot(lib, entry, timeline=row["id"])
    return next(r["timeline"] for r in data["rows"] if r["id"] == row["id"])


def desktop():
    from PySide6.QtWidgets import QApplication

    from runtime.queue_window import QueueWindow

    app = QApplication([])
    window = QueueWindow(None, lib, entry)
    window.show()

    def wait(predicate):
        until = time.monotonic() + 8
        while not predicate():
            assert time.monotonic() < until, window.health.text()
            app.processEvents()
            time.sleep(0.02)

    try:
        wait(lambda: window.valid and window.proxy.rowCount() == 3)
        window.table.selectRow(0)
        wait(lambda: window.timeline.isVisible() and window.timeline.rowCount() == 10)
        assert [window.timeline.item(4, j).text() for j in range(4)] == ["6", "1", "bell.1", "2"]
        window.table.selectRow(1)
        wait(lambda: window.timeline.isVisible() and "0 events" in window.timeline_title.text())
        assert window.timeline.rowCount() == 0
        window.table.clearSelection()
        assert not window.timeline.isVisible()
    finally:
        window.close()
        app.processEvents()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import queue_view
    from runtime.studio import Library

    kit = tmp / "independent engine"
    call("sdk", "new", "events", kit)
    source = kit / "engine.py"
    original = source.read_text()
    source.write_text("raise RuntimeError()")
    (provider,) = project("discover", kit, "--kind", "engine", "--capability", "dated_events")
    assert provider["view"] == "timeline" and "measurement" not in provider
    assert not project("discover", kit, "--capability", "integer_series")
    source.write_text(original)
    manifest = kit / "project.json"
    invalid = kit / "bad.json"
    doc = json.loads(manifest.read_text())
    doc["tasks"][0]["recipe"] = "invalid.json"
    invalid.write_text(json.dumps(doc))
    assert "rejected configuration" in project("plan", invalid, code=2)
    plan = project("plan", manifest)
    assert plan["tasks"][0]["storage"]["event_limit"] == 52
    root = tmp / "experiment"
    project("submit", root, manifest)
    lib = Library(tmp / "library", prefix / "bin")
    entry = lib.remember(root)
    for command, target in (("hold", "held"), ("release", "queued")):
        row = queue_view.snapshot(lib, entry)["rows"][0]
        assert command in queue_view.actions([row], False)
        queue_view.issue(lib, entry, command, [row], False)
        assert project("status", root)["tasks"][row["task"]]["state"] == target
    result = project("run", root)
    attempts = result["tasks"]["chimes/bells"]["attempts"]
    assert attempts[0]["counts"]["dated_events"] == 10
    run = timeline("chimes/bells")
    assert not {"samples", "views", "series"}.intersection(run)
    assert timeline("chimes/silent")["events"] == []
    expected = []
    for tick in range(1, 13):
        due = [n for n in (2, 3) if tick % n == 0]
        for i, n in enumerate(due):
            expected.append(
                {"tick": tick, "kind": "bell." + str(n - 2), "value": tick // n, "ordinal": i}
            )
    assert run["events"] == expected
    assert timeline("chimes/suffix")["events"] == [e for e in expected if e["tick"] >= 6]
    project("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        rows = db.execute(
            "SELECT tick,ordinal,kind,value FROM dated_events WHERE attempt=? ORDER BY tick,ordinal",
            (attempts[0]["id"],),
        ).fetchall()
        assert rows == [(e["tick"], e["ordinal"], e["kind"], e["value"]) for e in expected]
        assert not db.execute("SELECT * FROM measurements").fetchall()
    if "--qt" in sys.argv:
        desktop()
    offline = tmp / "offline"
    project("export", root, offline)
    source.write_text("raise RuntimeError()")
    assert project("history", offline, "chimes/bells")["attempts"][0]["report"]["runs"] == [run]
    assert timeline("chimes/bells") == run
    report = root / attempts[0]["report"]
    report.write_text("{}")
    try:
        timeline("chimes/bells")
    except ValueError as exc:
        assert "changed report" in str(exc)
    else:
        raise AssertionError("showed changed event report")

    doc["tasks"] = doc["tasks"][:1]
    doc["tasks"][0]["recipe"] = "recipe.json"
    invalid.write_text(json.dumps(doc))
    for i, (expr, error) in enumerate(
        [
            ("[{'kind':'ping','value':1}]*5", "event budget"),
            ("[{'kind':'ping','value':True}]", "expected integer"),
            ("[{'kind':'ping','value':1,'tick':0}]", "invalid event"),
        ]
    ):
        source.write_text(
            original + f"\ndef observe(state):\n    return {expr} if state['tick']==7 else []\n"
        )
        bad = tmp / f"bad-{i}"
        project("submit", bad, invalid)
        attempt = project("run", bad, code=1)["tasks"]["chimes/bells"]["attempts"][0]
        assert error in attempt["reason"] and attempt["latest_common_step"] == 6
        failed = project("inspect", bad, "chimes/bells")["attempts"][0]["report"]
        assert failed["runs"][0]["events"] is None and not failed["attempts"][0]["selected"]
