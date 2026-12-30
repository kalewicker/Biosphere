"""Installed Studio preservation, independent reconstruction and target checks."""

import json
import os
import subprocess
import sys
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
    raise AssertionError("Unexpected transfer success")


def check_context():
    db = museum.Museum(lib)
    data = field_context.card()
    key = db.add("Context", data)
    restored = field_context.restore(db, key)
    assert restored == data
    assert next(db.history(key))["status"] == "restored"
    assert len(data["trials"]) == 10
    for radius in range(5):
        peak, control = (data["trials"][i] for i in (radius, radius + 5))
        assert peak["center"] != control["center"]
        assert peak["halo"] == control["halo"] == radius
        assert (
            len(peak["sites"])
            == len(control["sites"])
            == min(9, 2 * radius + 1) * min(7, 2 * radius + 1)
        )
        for row in [radius, radius + 5]:
            t = data["trials"][row]
            y, x = divmod(t["center"], 9)
            for index in range(13):
                intact = field_context.frame(data, index)
                isolated = field_context.frame(data, index, row)
                assert isolated.tick == intact.tick == index + 4
                assert intact.pick(x, y)[2][1] == t["intact_v"][index]
                assert isolated.pick(x, y)[2][1] == t["observed_v"][index]
                if not index:
                    for site in range(63):
                        v, u = divmod(site, 9)
                        expected = intact.pick(u, v)[2] if site in t["sites"] else (1, 0)
                        assert isolated.pick(u, v)[2] == expected
    assert data["trials"][0]["outcome"] == "lost at assay"
    assert data["trials"][4]["world_exact"]
    clone = db.clone(key, "Offline")
    with patch.object(lib, "binary", tmp / "absent"):
        rejected(lambda: field_context.restore(db, clone), "Missing biosphere-field")
        assert field_context.frame(db.get(clone), 8, 0).tick == 12
    assert next(museum.Museum(lib).history(clone))["status"] == "rejected"
    data["context"]["profile"]["assay"] = 7
    changed = db.add("Wrong context", data)
    rejected(lambda: field_context.restore(db, changed), "mismatch")
    assert next(db.history(changed))["status"] == "rejected"
    data = db.get(key)
    data["intact"][0] = data["intact"][1]
    damaged = db.add("Changed checkpoint", data)
    rejected(lambda: field_context.restore(db, damaged), "Changed E10 field checkpoint")
    assert next(db.history(damaged))["status"] == "rejected"


def check():
    db = museum.Museum(lib)
    source = visual.World(visual.glider(), {"starter": "glider"})
    tracked = visual.component(source.frame, (10, 6))
    data = museum.capture(source, tracked)
    key = db.add("From Visual Life", data)
    source.advance()
    assert museum.source(db.get(key)).tick == 0
    copy = db.clone(key, "Clone")
    cards = dict(db.entries())
    assert cards[copy]["parent"] == key and cards[copy]["data"] == cards[key]["data"]
    db = museum.Museum(studio.Library(tmp / "lib", binary))
    preview = db.preview(copy, dx=-10, dy=-6)
    assert preview.differences == [0] * 13 and len(preview.sites) == 5
    fresh = db.confirm(preview)
    for frame in preview.restored:
        assert fresh.frame.raw == frame.raw
        fresh.advance()
    assert db.get(copy) == data and db.get(key) == data
    assert next(db.history(copy))["status"] == "restored"
    assert not list(db.history(key))
    # A component in a larger scene need not reconstruct the whole scene.
    mixed = source.edited(Draft(source.frame).preview("paint", [(0, 0), (1, 1)]))
    part = db.add("Extract", museum.capture(mixed, visual.component(mixed.frame, (9, 7))))
    assert db.preview(part).differences[0] == 2
    layout = {
        "pan": [0, 0],
        "zoom": 1,
        "hidden": False,
        "sidebar": True,
        "speed": 3,
        "follow": None,
    }
    occupied = db.store.save(source, layout, "Occupied")
    rejected(lambda: db.preview(key, occupied), "empty world")
    other = museum.life_frame(32, 24, False, 0, bytes(768))
    fixed = db.store.save(visual.World(other, {}), layout, "Fixed")
    rejected(lambda: db.preview(key, fixed), "boundary")
    empty = visual.World(museum.blank(data), {})
    db.store.save(empty, layout)
    stale = db.preview(key, "latest")
    empty.source = {"other": "same grid, different world"}
    db.store.save(empty, layout)
    rejected(lambda: db.confirm(stale), "Preview changed")
    assert [r["status"] for r in db.history(key)] == ["rejected"] * 3
    assert db.store.load("latest")[0].source == empty.source
    assert db.store.load(occupied)[0].frame == source.frame
    wrong = museum.capture(source)
    wrong["context"]["dependencies"].append("external input")
    blocked = db.add("Unresolved", wrong)
    rejected(lambda: db.preview(blocked), "context unavailable")
    card = museum.e10()
    reference = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures/e10-specimens.json").read_bytes()
    )["cards"]["glider"]
    assert card["sites"] == reference["sites"][0]
    assert card["reference"] == reference["source_sha256"][12:]
    example = db.add("E10 glider", card)
    translated = db.preview(example, dx=5, dy=4)
    assert translated.differences == [0] * 13
    native = subprocess.check_output(
        [binary / "biosphere-rules", "8", "12", "12"], input=translated.restored[0].raw[28:]
    )
    assert native == b"".join(f.raw[28:] for f in translated.restored)
    photo = db.add("Photograph", museum.photograph(source, b"\x89PNG\r\n\x1a\n"))
    assert "world" not in db.get(photo) and "sites" not in db.get(photo)
    for uid in [photo, db.clone(photo, "Reference")]:
        rejected(lambda uid=uid: db.preview(uid), "photograph")
    with lib.db() as conn:
        conn.execute("UPDATE specimen_data SET payload='{}' WHERE id=?", (cards[key]["data"],))
    rejected(lambda: db.preview(copy), "Corrupt specimen")


def desktop():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QInputDialog

    from runtime.museum_window import MuseumWindow, TargetWindow
    from runtime.studio_window import Home
    from runtime.visual_window import VisualWindow

    app = QApplication([])
    library = studio.Library(tmp / "qt", binary)
    home = Home(library)
    home.show()
    home.visual.click()
    app.processEvents()
    visual_window = home.findChild(VisualWindow)
    visual_window.track((10, 6))
    visual_window.toggle()

    def cancel_capture():
        active = app.activeModalWidget()
        if active:
            active.reject()

    QTimer.singleShot(50, cancel_capture)
    visual_window.museum.click()
    assert not visual_window.timer.isActive()
    window = MuseumWindow(visual_window, library, visual_window)
    window.show()
    app.processEvents()

    def name(control, text):
        with patch.object(QInputDialog, "getText", return_value=(text, True)):
            control.click()
        app.processEvents()
        assert window.title.text() == text, window.status.text()
        return window.key

    orig = name(window.capture, "Morning glider")
    clone = name(window.clone, "Glider copy")
    assert orig != clone and window.restore.isEnabled()
    photo = name(window.photo, "Still image")
    assert not window.restore.isEnabled() and "Cannot resume" in window.details.text()
    assert window.store.get(photo)["png"].startswith("89504e47")
    window.example.click()
    assert window.restore.isEnabled() and window.cards.count() == 4
    window.grid.click()
    window.kind.setCurrentIndex(2)
    assert window.key == photo and not window.restore.isEnabled()
    window.kind.setCurrentIndex(0)
    window.query.setText("no such card")
    assert window.key is None and not window.restore.isEnabled()
    window.query.setText("Glider copy")
    assert window.key == clone
    window.query.clear()
    window.grid.click()
    window.cards.setCurrentRow(2)
    app.processEvents()
    assert window.key == clone
    if os.getenv("UI12_CAPTURE"):
        assert window.grab().save(os.environ["UI12_CAPTURE"])
    layout = visual_window.layout_data()
    window.store.store.save(visual_window.world, layout, "Occupied")
    result = []

    def confirm():
        dialog = app.activeModalWidget()
        if not isinstance(dialog, TargetWindow):
            return
        try:
            dialog.targets.setCurrentIndex(1)
            result.append(not dialog.commit.isEnabled())
            dialog.check.click()
            result.append(not dialog.commit.isEnabled() and "empty" in dialog.status.text())
            dialog.targets.setCurrentIndex(0)
            dialog.dx.setValue(5)
            dialog.check.click()
            dialog.slider.setValue(12)
            result.append(dialog.views[1].frame.tick == 12)
            if os.getenv("UI12_CAPTURE"):
                dialog.grab().save(os.environ["UI12_CAPTURE"] + ".target.png")
            dialog.commit.click()
        finally:
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(100, confirm)
    window.restore.click()
    app.processEvents()
    assert result == [True] * 3, result
    restored = visual_window.findChild(VisualWindow)
    assert restored and restored.world.source["specimen"] == clone
    assert restored.world.frame.tick == 0 and not restored.timer.isActive()
    assert restored.world.frame.raw[28:] == museum.shifted(visual_window.world.frame, 5, 0)
    assert [e["status"] for e in museum.Museum(library).history(clone)] == ["restored", "rejected"]
    restored.close()
    from runtime.field_context_window import Comparison

    panel = MuseumWindow(None, library)
    panel.field.click()
    panel.kind.setCurrentIndex(4)
    assert panel.restore.isEnabled() and "halos" in panel.restore.text()
    dialog = Comparison(panel, panel.store, panel.key)
    dialog.show()
    app.processEvents()
    for row in range(10):
        dialog.table.selectRow(row)
        dialog.slider.setValue(4 + row)
        assert dialog.views[1].frame == field_context.frame(dialog.data, row, row)
        assert dialog.views[0].frame.tick == 4 + row
    with patch.object(library, "binary", tmp / "missing"):
        dialog.verify.click()
        assert "Missing biosphere-field" in dialog.status.text()
        dialog.slider.setValue(16)
        assert dialog.views[1].frame.tick == 16
    dialog.verify.click()
    assert "verified" in dialog.status.text(), dialog.status.text()
    assert [r["status"] for r in panel.store.history(panel.key)] == ["restored", "rejected"]
    if os.getenv("UI16_CAPTURE"):
        assert dialog.grab().save(os.environ["UI16_CAPTURE"])
    dialog.close()
    panel.close()
    visual_window.close()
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
    from runtime import field_context, museum, studio, visual
    from runtime.regions import Draft

    lib = studio.Library(tmp / "lib", binary)
    check()
    check_context()
    if "--qt" in sys.argv:
        desktop()
