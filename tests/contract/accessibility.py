"""UI18 installed keyboard journey and disappearing screen at 200 percent."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
os.environ["QT_SCALE_FACTOR"] = "2"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6 import QtWidgets as W
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest


def key(code, modifier=Qt.NoModifier):
    target = app.focusWidget()
    assert target
    QTest.keyClick(target, code, modifier)
    app.processEvents()


def focus(target):
    for _ in range(80):
        if app.focusWidget() == target:
            app.processEvents()
            assert target.visibleRegion().isEmpty() is False, target
            return
        key(Qt.Key_Tab)
    raise AssertionError((target, app.focusWidget()))


def press(target):
    focus(target)
    key(Qt.Key_Space)


def capture(widget, name):
    image = widget.grab()
    assert image.devicePixelRatio() == 2
    assert image.save(str(evidence / (name + ".png")))


def layouts(home):
    layout = home.workspace
    primary = QRect(0, 0, 1440, 900)
    secondary = QRect(-1200, 0, 1200, 860)
    with patch.object(desktop, "screens", return_value=[primary, secondary]):
        for width, height in [(1280, 800), (960, 640), (640, 430)]:
            home.resize(width, height)
            app.processEvents()
            assert layout.tabs.count() == 1 + int(width < 1024)
            capture(home, str(width))
        key(Qt.Key_F6)
        assert layout.tabs.currentIndex() == 1
        key(Qt.Key_F6)
        assert layout.tabs.currentIndex() == 0
        mod = Qt.ControlModifier | Qt.ShiftModifier
        key(Qt.Key_U, mod)
        assert layout.dock.isFloating()
        layout.dock.setGeometry(-1000, 50, 440, 600)
        home.activateWindow()
        app.processEvents()
        key(Qt.Key_S, mod)
        saved = json.loads(layout.path.read_text())
        assert saved["floating"] and saved["panel"][0] < 0
        key(Qt.Key_0, mod)
        assert not layout.dock.isFloating()
        key(Qt.Key_R, mod)
        assert secondary.contains(layout.dock.geometry())
    with patch.object(desktop, "screens", return_value=[primary]):
        layout.recover()
        app.processEvents()
        assert primary.contains(layout.dock.geometry())
        layout.restore()
        assert layout.dock.isFloating() and primary.contains(layout.dock.geometry())
        layout.reset()
        assert not layout.dock.isFloating()
        reopened = Home(home.library)
        reopened.show()
        app.processEvents()
        assert reopened.workspace.dock.isFloating()
        assert primary.contains(reopened.workspace.dock.geometry())
        assert (reopened.width(), reopened.height()) == (640, 430)
        reopened.close()
        layout.path.write_text("broken")
        layout.restore()
        assert "defaults" in home.statusBar().currentMessage()


def journey(home):
    def button(window, text):
        return next(
            b for b in window.findChildren(W.QPushButton) if b.text() == text and b.isVisible()
        )

    home.activateWindow()
    app.processEvents()
    with patch.object(Gallery, "exec", lambda w: w.show()):
        press(button(home, "Starter gallery"))
    gallery = home.findChild(Gallery)
    with (
        patch.object(home, "destination", return_value=tmp / "world"),
        patch.object(Tutorial, "exec", lambda w: w.show()),
    ):
        press(gallery.guide)
    guide = home.findChild(Tutorial)

    def advance():
        page = guide.index
        press(guide.next)
        until = time.monotonic() + 25
        while guide.pending and time.monotonic() < until:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        assert guide.index == page + 1, guide.note.text()

    advance()
    view = guide.views[0]
    focus(view)
    key(Qt.Key_Right)
    assert view.selection == (1, 0)
    key(Qt.Key_Plus)
    assert view.zoom > 1
    advance()
    press(button(guide, "Tick 25"))
    assert all(v.frame is None for v in guide.views)
    press(button(guide, "Tick 28"))
    assert all(v.frame.tick == 28 for v in guide.views)
    advance()
    assert not guide.next.isEnabled()
    focus(guide.cells)
    key(Qt.Key_Down)
    cell = guide.cells.currentData()
    assert cell in coordinates(guide.guide.pin)
    advance()
    g = guide.guide
    frames = g.comparison.frames(24)
    assert frames[0].raw == frames[1].raw
    assert g.comparison.difference(frames) == (1, [[*cell, 1, 0]])
    panels = guide.body.findChild(W.QTabWidget)
    assert panels.count() == 3
    focus(panels.tabBar())
    key(Qt.Key_Right)
    assert panels.currentIndex() == 1
    key(Qt.Key_Right)
    assert panels.currentIndex() == 2
    focus(guide.views[2])
    capture(guide, "branches")
    advance()
    advance()
    out = tmp / "report.html"
    with patch.object(W.QFileDialog, "getSaveFileName", return_value=(str(out), "")):
        press(guide.next)
    assert out.read_text() == g.report()
    guide.close()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    evidence = Path(os.environ.get("UI18_CAPTURE", folder))
    evidence.mkdir(parents=True, exist_ok=True)
    supplied = Path(sys.argv[1]).resolve()
    prefix = supplied.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", prefix],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import desktop
    from runtime.studio_window import Gallery, Home, Library
    from runtime.tutorial import coordinates
    from runtime.tutorial_window import Tutorial

    app = W.QApplication([])
    trace = []
    app.focusChanged.connect(
        lambda _, w: (
            trace.append(
                w.accessibleName()
                or (w.text() if isinstance(w, W.QAbstractButton) else w.metaObject().className())
            )
            if w
            else None
        )
    )
    home = Home(Library(tmp / "library", prefix / "bin"))
    for action in home.actions():
        action.triggered.connect(lambda checked=False, a=action: trace.append(a.objectName()))
    home.show()
    app.processEvents()
    layouts(home)
    journey(home)
    home.close()
    (evidence / "focus.json").write_text(json.dumps(trace))
