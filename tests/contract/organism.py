"""Installed particle editor, local development, exchange and exact replay."""

import os
import random
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Unexpected success")


def check():
    points = [[0, 0], [1, 1], [8, 8]]
    data = m.specimen(points, "SAP", [[0, 1, 1], [1, 2, -1]], [4, 4, 4])
    child = m.offspring(data)
    assert child["stores"] == [0] * 3 and m.restore(child) == m.restore(data)
    reject(lambda: m.specimen(points, "SAP", [[0, 1, 1]], [0] * 3))
    reject(lambda: m.specimen(points, "SSP", [[0, 1, 1], [1, 2, 0]], [0] * 3))
    reject(lambda: m.restore(dict(data, selector="unknown")))
    reject(lambda: m.restore(dict(data, stores=[17, 0, 0])))
    initial = m.blank()
    reject(lambda: m.insert(dict(initial, field=[]), data))
    reject(lambda: m.insert(initial, data, 20))
    assert initial == m.blank()
    world = m.insert(initial, data)
    assert len(m.groups(world["particles"])) == 2
    first = world["events"][0]["mapping"]
    assert len(set(first.values())) == 3
    before = deepcopy(world)
    world, flux = m.advance(world)
    assert flux == [["water", first["0"], 1]]
    world, flux = m.advance(world)
    assert [first["1"], "water", 1] in flux
    for sign in (-1, 0):
        alt = m.insert(initial, m.specimen(points, "SAP", [[0, 1, sign], [1, 2, -1]], [4] * 3))
        alt, flux = m.advance(m.advance(alt)[0])
        assert all(b != "water" for a, b, v in flux)
    assert before == m.insert(initial, data)
    reject(lambda: m.insert(world, data))
    world = m.insert(world, child, 12, 1)
    assert set(first.values()).isdisjoint(world["events"][1]["mapping"].values())
    for _ in range(12):
        world, _ = m.advance(world)
        assert m.inventory(world) == m.inventory(initial) + 12 and min(world["field"]) >= 0
    key = db.add("Test", child)
    rec = {"events": world["events"], "tick": world["tick"], "world_sha256": m.digest(world)}
    db.record(key, "inserted", rec)
    reopened = museum.Museum(studio.Library(tmp / "lib", binary))
    assert m.replay(reopened.get(key), next(reopened.history(key))["details"]) == world
    reject(lambda: m.replay(data, rec))
    reject(lambda: m.replay(child, dict(rec, world_sha256="bad")))
    rec["events"][0]["mapping"]["0"] = "bad"
    reject(lambda: m.replay(child, rec))


def desktop():
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    from runtime.museum_window import MuseumWindow
    from runtime.organism_window import RING, Editor

    app = W.QApplication([])
    w = Editor(None, db)
    w.show()
    app.processEvents()

    def click(site):
        x, y = site
        QTest.mouseClick(
            w.canvas,
            Qt.LeftButton,
            pos=(w.canvas.origin + QPointF(x * w.canvas.scale, y * w.canvas.scale)).toPoint(),
        )

    for site in RING:
        click(site)
    w.mode.setCurrentIndex(1)
    click(RING[0])
    assert w.body["points"] == RING and len(w.body["bonds"]) == 8
    w.codes.setText("SPAPPPPP")
    w.apply_genes()
    w.amount.setValue(6)
    w.edge.setCurrentIndex(1)
    w.set_weight(-1)
    data = w.data()
    rng = random.getstate()
    w.once.click()
    assert w.scratch["tick"] == 1 and w.flux
    for box in w.layers.values():
        baseline = w.canvas.grab().toImage()
        box.click()
        assert baseline != w.canvas.grab().toImage()
        box.click()
    w.preview(8)
    assert w.scratch["tick"] == 8 and w.world == m.blank() and w.data() == data
    assert random.getstate() == rng
    w.preview(1, True)
    assert m.inventory(w.scratch) == m.inventory(m.blank())
    w.paste.click()
    assert w.world == m.insert(m.blank(), data)
    w.advance()
    old = deepcopy(w.world)
    w.paste.click()
    assert "collision" in w.status.text() and old == w.world and w.data() == data
    assert next(db.history(w.saved))["status"] == "rejected"
    w.dx.setValue(10)
    with patch.object(db, "record", side_effect=OSError("disk full")):
        w.paste.click()
        assert "disk full" in w.status.text() and old == w.world and w.data() == data
    w.paste.click()
    assert len(w.world["events"]) == 2
    other = Editor(None, db, w.saved)
    other.replay.click()
    assert other.world == w.world and other.data() == data
    home = MuseumWindow(None, lib)
    home.kind.setCurrentIndex(3)
    home.reload(w.saved)
    assert home.key == w.saved and home.restore.isEnabled()
    w.draft()
    app.processEvents()
    if os.getenv("BIOSPHERE_EDITOR_SCREENSHOT"):
        assert w.grab().save(os.environ["BIOSPHERE_EDITOR_SCREENSHOT"])
    for window in (home, other, w):
        window.close()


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
    from runtime import museum, studio
    from runtime import organism as m

    lib = studio.Library(tmp / "lib", binary)
    db = museum.Museum(lib)
    check()
    if "--qt" in sys.argv:
        desktop()
