"""Installed W01 tutorial, journal isolation and private evidence links."""

import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def rejected(fn, reason):
    try:
        fn()
    except ValueError as exc:
        assert reason in str(exc), exc
        return
    raise AssertionError("Unexpected tutorial success")


def check():
    root = tmp / "world"
    gallery.create(binary, "boundary", root)
    entry = lib.remember(root)
    g = Guide(lib, entry)
    assert g.stage == 0 and g.boundaries == {"wall": "fixed_zero", "torus": "periodic"}
    g.run(MODEL)
    g.observe()
    assert sorted(map(list, coordinates(g.original))) == sorted(g.fixture)
    assert not g.timeline.frames(25) and len(g.timeline.frames(28)) == 2
    rejected(lambda: g.fork((0, 0)), "occupied")
    first, last = coordinates(g.pin)[::4]
    extra = regions.submit(g.project, g.parent, regions.Draft(g.pin).preview("erase", [first]))
    g.fork(last)
    assert g.project.inspect(extra)["state"] == "queued"
    assert g.comparison.difference(g.comparison.frames(24)) == (1, [[*last, 1, 0]])
    g = Guide(lib, entry)
    assert g.stage == 4
    g.preserve()
    g = Guide(lib, entry)
    assert g.stage == 5
    rejected(g.report, "Incomplete")
    g.restore()
    before = g.project.status()["tasks"]
    report = g.report()
    for key in ("recipe", "timeline", "fork", "museum"):
        assert f'href="#{key}"' in report and f'id="{key}"' in report
    again = Guide(studio.Library(tmp / "lib", binary), entry)
    assert again.report() == report and again.project.status()["tasks"] == before
    assert len(list(g.db.history(g.state["card"]))) == 1
    with lib.db() as db:
        db.execute("DELETE FROM transfers")
    rejected(g.report, "Missing matching transfer")
    (root / "starter/study.yaml").write_text("changed")
    rejected(lambda: Guide(lib, entry), "original W01")


def desktop():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton

    from runtime.studio_window import STYLE, Gallery, Home
    from runtime.tutorial_window import Tutorial

    app = QApplication([])
    app.setStyleSheet(STYLE)
    local = studio.Library(tmp / "qt", binary)
    home = Home(local)
    gallery_window = Gallery(home)
    gallery_window.show()
    root = tmp / "guided"
    with (
        patch.object(home, "destination", return_value=root),
        patch.object(Tutorial, "exec", new=lambda w: w.show()),
    ):
        gallery_window.guide.click()
    window = home.findChild(Tutorial)
    assert window

    def click(name):
        next(b for b in window.body.findChildren(QPushButton) if b.text() == name).click()
        app.processEvents()

    def forward():
        i = window.index
        window.next.click()
        for _ in range(1500):
            app.processEvents()
            time.sleep(0.01)
            if not window.pending:
                break
        assert window.index == i + 1, window.note.text()
        app.processEvents()

    def pick(cell):
        view = window.views[0]
        center, scale = view.geometry_world()
        point = view.origin() + (QPointF(*cell) + QPointF(0.5, 0.5) - center) * scale
        QTest.mouseClick(view, Qt.LeftButton, pos=point.toPoint())
        assert view.selection == cell

    forward()
    cell = coordinates(window.views[0].frame)[0]
    pick(cell)
    click("Zoom in")
    assert window.views[0].zoom > 1
    pick(cell)
    forward()
    click("Tick 25")
    assert all(v.frame is None for v in window.views)
    click("Tick 28")
    assert all(v.frame.tick == 28 for v in window.views)
    forward()
    assert not window.next.isEnabled()
    cell = coordinates(window.guide.pin)[2]
    pick(cell)
    assert window.cells.currentData() == cell
    forward()
    click("Four steps later   /   28")
    assert window.views[0].frame.raw == window.views[1].frame.raw
    if os.getenv("LIB02_CAPTURE"):
        assert window.grab().save(os.environ["LIB02_CAPTURE"])
    forward()
    forward()
    out = tmp / "report.html"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
        window.next.click()
    assert out.read_text() == window.guide.report()
    window.close()
    home.close()
    local = studio.Library(tmp / "qt", binary)
    home = Home(local)
    with patch.object(Tutorial, "exec", new=lambda w: w.show()):
        home.action(local.recents()[0], "Guided tutorial")
    window = home.findChild(Tutorial)
    assert window.index == 6
    click("Fork")
    assert window.index == 4
    window.back.click()
    assert window.cells.currentData() == cell and not window.cells.isEnabled()
    window.close()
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
    from runtime import gallery, regions, studio
    from runtime.tutorial import MODEL, Guide, coordinates

    lib = studio.Library(tmp / "lib", binary)
    check()
    if "--qt" in sys.argv:
        desktop()
