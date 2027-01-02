"""Exercise the installed scratch rig, with optional keyboard and rendering checks."""

import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def journey():
    study = neuro.sweep(binary, 400, 1000, 12000, 0, metal)
    source = study["original"]
    assert len(source["frames"]) == 960
    assert neuro.spikes(source["emissions"], 0) == [10425]
    assert neuro.spikes(source["emissions"], 1) == [13925]
    assert [(e["contact"], e["arrival_us"]) for e in source["arrivals"]] == [
        (10, 11425),
        (11, 11925),
    ]
    checkpoint = json.dumps(source)
    for event, expected in zip(source["arrivals"], ([], [14200]), strict=True):
        compared = neuro.fork(binary, study, event)
        assert neuro.spikes(neuro.trace(compared, "emissions"), 1) == expected
        assert json.dumps(source) == checkpoint
    assert not neuro.sweep(binary, 0, 0, 25, 0, metal)["original"]["arrivals"]
    try:
        neuro.sweep(binary, 400, 1, 25, 0, metal)
    except ValueError as exc:
        assert "25 µs" in str(exc)
    else:
        raise AssertionError("Off-grid pulse accepted")


def desktop():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog

    from runtime.neuro_window import NeuroLab
    from runtime.studio import Library
    from runtime.studio_window import Home

    errors = []
    sys.excepthook = lambda _, exc, tb: errors.append(exc)
    app = QApplication([])
    home = Home(Library(tmp / "library", binary))
    home.show()

    def key(widget, k=Qt.Key_Space):
        widget.setFocus()
        QTest.keyClick(widget, k)
        app.processEvents()

    with (
        patch.object(NeuroLab, "exec", new=lambda w: w.show()),
        patch.object(NeuroLab, "deleteLater"),
    ):
        key(home.neuro)
    rig = home.findChild(NeuroLab)
    assert rig and rig.isVisible()

    def wait():
        deadline = time.monotonic() + 30
        while rig.timer.isActive() and time.monotonic() < deadline:
            QTest.qWait(15)
        assert rig.study and rig.export.isEnabled(), rig.status.text()

    wait()
    if metal:
        key(rig.device, Qt.Key_Down)
    key(rig.current, Qt.Key_Up)
    assert not rig.export.isEnabled() and not rig.compare.isEnabled()
    key(rig.current, Qt.Key_Down)
    key(rig.run)
    wait()
    assert rig.study["original"]["placement"]["backend"] == (
        "metal" if metal else "cpu"
    )
    assert "4,800.000" in rig.status.text() and rig.cursor.value() * 25 == 11425
    assert rig.events.count() == 2 and rig.spike.count() == 2
    key(rig.spike, Qt.Key_Down)
    assert rig.cursor.value() * 25 == 10425, rig.cursor.value()
    key(rig.compare)
    wait()
    assert "Suppressed   none" in rig.effect.text() and "13,925" in rig.state.text()
    assert len(rig.plot.series) == 2 and not rig.grab().isNull()
    key(rig.events, Qt.Key_Down)
    assert "fork" not in rig.study and len(rig.plot.series) == 1
    assert rig.cursor.value() * 25 == 11925
    key(rig.compare)
    wait()
    assert "14,200" in rig.effect.text()
    path = tmp / "evidence.json"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
        key(rig.export)
    saved = json.loads(path.read_text())
    assert saved == rig.study and saved["fork"]["event"]["contact"] == 11
    assert (
        saved["fork"]["suppress_delivery"]["checkpoint"]["body"]["journal"][0]["action"]
        == "suppress_delivery"
    )
    key(rig.site, Qt.Key_Down)
    key(rig.run)
    wait()
    assert not rig.compare.isEnabled() and "No deliveries" in rig.effect.text()
    rig.close()
    home.close()
    sys.excepthook = sys.__excepthook__
    assert not errors, errors


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    if "--installed" in sys.argv:
        prefix = Path(sys.argv[1]).resolve()
    else:
        prefix = tmp / "install"
        subprocess.run(
            [
                "cmake",
                "--install",
                Path(sys.argv[1]).resolve().parent,
                "--prefix",
                prefix,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    binary = prefix / "bin"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import neuro

    metal = "--metal" in sys.argv
    journey()
    if "--qt" in sys.argv:
        desktop()
