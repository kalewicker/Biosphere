"""Installed observer-free Life, camera continuity and private bookmarks."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected invalid operation to be rejected")


def reference():
    root = tmp / "parent"
    gallery.create(binary, "boundary", root)
    entry = lib.remember(root)
    project = lib.project(entry)
    head = project.run()["head"]
    rows = lib.streams(lib.refresh(entry))
    assert len(rows) == 2
    for row in rows:
        start = read_frame(root, row, 0)
        world = visual.World(start, {"worker": row["worker"]})
        for tick in range(49):
            if str(tick) in row["frames"]:
                assert world.frame.raw == read_frame(root, row, tick).raw
            world.advance()
    if "--qt" in sys.argv:
        from PySide6.QtTest import QTest

        from runtime.laboratory import Laboratory
        from runtime.visual_window import VisualWindow

        lab = Laboratory(lib, entry, rows[0])
        lab.show()
        for _ in range(50):
            if lab.loaded is not None:
                break
            QTest.qWait(40)
        lab.visual.click()
        window = lab.findChild(VisualWindow)
        assert window and window.world.frame.raw == lab.canvas.frame.raw
        window.advance()
        assert window.world.frame.tick == lab.canvas.frame.tick + 1
        window.close()
        lab.close()
        app.processEvents()
    assert project.status()["head"] == head


def check():
    start = visual.glider()
    track = visual.component(start, (10, 6))
    world = visual.World(start, {"starter": "glider"})
    for _ in range(140):
        prior = world.frame
        world.advance()
        track = visual.successor(prior, world.frame, track)
        assert len(track) == 5
    assert min(track) == (12, 19)
    line = Draft(start).preview("paint", [(0, 1), (4, 1)]).image()
    split = Draft(line).preview("erase", [(2, 1)]).image()
    assert not visual.successor(line, split, visual.component(line, (0, 1)))
    assert not visual.successor(split, line, visual.component(split, (0, 1)))
    stale = Draft(start).preview("paint", [(0, 1)])
    rejected(lambda: world.edited(stale))
    world = world.edited(Draft(world.frame).preview("paint", [(-1, 0), (1, 0)]))
    world.advance()
    world = world.edited(Draft(world.frame).preview("erase", [(0, 0)]))
    layout = {
        "pan": [0, 0],
        "zoom": 1,
        "hidden": True,
        "sidebar": False,
        "speed": 6,
        "follow": None,
    }
    store = visual.Store(lib)
    rejected(lambda: store.save(world, layout, ""))
    key = store.save(world, layout, "Wrapped edit")
    expected = world.frame.raw
    world.advance()
    store.save(world, layout)
    saved, settings = visual.Store(studio.Library(tmp / "lib", binary)).load(key)
    assert saved.frame.raw == saved.replay().raw == expected and settings == layout
    assert saved.record()["observers"] == [] and "counts" not in saved.record()
    assert [e["tick"] for e in saved.edits] == [140, 141]
    saved.edits[0]["event"]["points"][0][0] += 1
    rejected(saved.replay)
    with lib.db() as db:
        db.execute("UPDATE visual_marks SET payload='{}' WHERE id=?", (key,))
    rejected(lambda: store.load(key))


def desktop():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QInputDialog

    from runtime.studio_window import Home
    from runtime.visual_window import VisualWindow

    home = Home(lib)
    home.show()
    home.visual.click()
    app.processEvents()
    window = home.findChild(VisualWindow)
    assert window and window.isVisible()
    canvas = window.canvas

    def pt(x, y):
        center, scale = canvas.geometry_world()
        return (canvas.origin() + (QPointF(x + 0.5, y + 0.5) - center) * scale).toPoint()

    QTest.mouseClick(canvas, Qt.LeftButton, pos=pt(10, 6))
    assert len(window.tracked) == 5
    window.speed.setValue(20)
    QTest.keyClick(window, Qt.Key_H)
    assert not window.header.isVisible() and not window.side.isVisible()
    QTest.keyClick(window, Qt.Key_Space)
    for _ in range(40):
        QTest.qWait(30)
        if window.world.frame.tick >= 4:
            break
    QTest.keyClick(window, Qt.Key_Space)
    assert window.world.frame.tick >= 4 and not window.timer.isActive()
    assert window.tracked and canvas.geometry_world()[0].x() > 10.5
    QTest.keyClick(window, Qt.Key_H)
    app.processEvents()
    assert window.header.isVisible() and window.side.isVisible()
    window.tools["paint"].click()
    app.processEvents()
    original = window.world.frame
    window.panels(True)
    app.processEvents()
    QTest.mousePress(canvas, Qt.LeftButton, pos=pt(2, 3))
    QTest.mouseRelease(canvas, Qt.LeftButton, pos=pt(5, 3))
    assert len(window.pending.changes) == 4
    assert window.world.frame == original and not window.run.isEnabled()
    assert window.header.isVisible()
    with patch.object(window.store, "save", side_effect=OSError("Full disk")):
        window.apply.click()
    assert window.world.frame == original and window.pending and "Full disk" in window.note.text()
    window.apply.click()
    assert window.header.isHidden()
    window.panels(False)
    app.processEvents()
    assert len(window.world.edits) == 1 and window.world.frame.tick == original.tick
    window.tools["erase"].click()
    QTest.mouseClick(canvas, Qt.LeftButton, pos=pt(2, 3))
    QTest.keyClick(window, Qt.Key_Escape)
    assert not window.pending and window.world.frame.pick(2, 3)[2] == (1,)
    window.tools["follow"].click()
    QTest.mouseClick(canvas, Qt.LeftButton, pos=pt(3, 3))
    canvas.magnify(1.3)
    window.panels(True)
    with patch.object(QInputDialog, "getText", return_value=("My bookmark", True)):
        QTest.keyClick(window, Qt.Key_M)
    key = window.marks.currentData()
    assert key and key != "latest"
    expected = window.world.frame.raw
    window.panels(False)
    window.advance()
    window.close()
    app.processEvents()
    other = VisualWindow(None, studio.Library(tmp / "lib", binary))
    other.show()
    app.processEvents()
    other.marks.setCurrentIndex(other.marks.findData(key))
    other.load.click()
    assert other.world.frame.raw == other.world.replay().raw == expected
    assert other.header.isHidden() and other.tracked and other.canvas.zoom == 1.3
    assert other.speed.value() == 20 and other.history.count() == 1
    QTest.keyClick(other, Qt.Key_H)
    app.processEvents()
    assert other.header.isVisible() and other.side.isVisible()
    if os.getenv("UI11_CAPTURE"):
        assert other.grab().save(os.environ["UI11_CAPTURE"])
    other.close()
    home.close()
    app.processEvents()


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
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import gallery, studio, visual
    from runtime.frames import read_frame
    from runtime.regions import Draft

    lib = studio.Library(tmp / "lib", binary)
    if "--qt" in sys.argv:
        from PySide6.QtWidgets import QApplication

        app = QApplication([])
    with patch.object(
        subprocess, "run", side_effect=AssertionError("Unexpected worker or observer")
    ):
        check()
        if "--qt" in sys.argv:
            desktop()
    assert not lib.recents() and not list(tmp.rglob("journal.sqlite"))
    reference()
