"""Installed draft editing, immutable dispatch, and optional Qt field navigation."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def blocked(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected refusal")


def exercise(tmp, binary, life, water):
    from runtime.builder import Draft
    from runtime.gallery import BUNDLE

    external = (BUNDLE / "retry/study.yaml").read_text()
    for source in (
        external,
        external.replace("  - {id: baseline, set: {}}", "  [{id: baseline, set: {}}]"),
    ):
        d = Draft(binary, source)
        parameter = "/model/parameters/fault"
        d.add_arm(0, "healthy", parameter, "none")
        assert not d.issues and len(d.preview["jobs"]) == 6
        assert d.resolved()["effective_models"]["healthy"]["parameters"]["fault"] == "none"
        blocked(lambda d=d, parameter=parameter: d.add_arm(1, "healthy", parameter, "none"))
        d.edit(1, ("treatments", 1, "set", parameter), "none")
        assert not d.issues and len(d.preview["models"]) == 1
        d.undo()
        d.undo()
        assert d.source == source
    source = "# preserved λ\r\n" + life.replace("\n", "\r\n").replace(
        "128}", "128} # dormant device budget"
    )
    d = Draft(binary, source)
    assert not d.issues, d.issues
    assert d.constraints(("model", "parameters", "width"))["minimum"] == 3
    assert d.constraints(("treatments", 0, "set", "/model/parameters/boundary"))["enum"] == [
        "periodic",
        "fixed_zero",
    ]
    old = d.preview["study_sha256"]
    key = "/model/parameters/boundary"
    for i, value in enumerate(("fixed_zero", "periodic")):
        d.edit(i, ("treatments", i, "set", key), value)
        assert not d.issues, d.issues
    path = tmp / "edited.yaml"
    d.export(path)
    expected = source.replace('": periodic}', '": "fixed_zero"}').replace(
        '": fixed_zero}', '": "periodic"}'
    )
    assert path.read_bytes() == expected.encode()
    assert d.preview["study_sha256"] != old
    assert d.preview["recipe"]["execution"]["budget_per_run"]["device_mib"] == 128
    assert d.resolved()["effective_models"]["wall"]["parameters"]["boundary"] == "periodic"
    blocked(lambda: d.edit(0, ("study", "id"), "stale"))
    blocked(lambda: d.queue(1, tmp / "stale"))
    status = d.queue(2, tmp / "frozen")
    lock = status["tasks"]["studio/model"]
    assert lock["study"] == d.preview["study_sha256"] and lock["state"] == "queued"
    d.undo()
    assert d.revision == 3 and d.source != expected
    d.replace(3, "bad: [")
    assert d.issues and d.document is None and d.preview
    blocked(lambda: d.queue(4, tmp / "invalid"))
    d.undo()
    d.edit(5, ("model", "parameters", "width"), 0)
    assert d.issues[0][0] == ("model", "parameters", "width"), d.issues
    blocked(lambda: d.queue(6, tmp / "invalid"))
    d.replace(6, life + "unknown_extension: {dormant: 9}\n")
    assert d.issues
    d.edit(7, ("study", "question"), "Another?")
    assert d.source.endswith("unknown_extension: {dormant: 9}\n") and d.issues
    blocked(lambda: d.queue(8, tmp / "invalid"))
    d.replace(8, life + "study: duplicate\n")
    assert d.issues and d.document is None
    assert not (tmp / "invalid").exists() and not (tmp / "stale").exists()

    def cli(*args):
        return json.loads(subprocess.check_output([binary / "biosphere", "project", *args]))

    result = cli("run", tmp / "frozen")["tasks"]["studio/model"]
    assert result["study"] == lock["study"] and result["state"] == "completed"
    doc = json.loads(water)
    del doc["links"]["fast/inlet"]
    d = Draft(binary, json.dumps(doc), True)
    key = ("links", "fast/inlet")
    assert d.issues[0][0] == key
    blocked(lambda: d.queue(0, tmp / "invalid"))
    d.edit(0, key, "source/enabled")
    assert d.issues and "unit mismatch" in d.issues[0][1]
    blocked(lambda: d.queue(1, tmp / "invalid"))
    d.edit(1, key, "source/outlet")
    assert not d.issues, d.issues
    assert d.queue(2, tmp / "water")["tasks"]["water/loop"]["state"] == "queued"
    assert cli("run", tmp / "water")["tasks"]["water/loop"]["state"] == "completed"


def desktop(tmp, binary, life, water):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from runtime.builder import Draft
    from runtime.builder_window import Builder
    from runtime.studio import Library
    from runtime.studio_window import Home, W

    app = W.QApplication([])
    home = Home(Library(tmp / "library", binary))
    w = Builder(home, Draft(binary, life))
    w.show()
    app.processEvents()
    assert w.submit.isEnabled() and w.matrix.rowCount() == 2
    assert "fixed_zero" in w.hint.text()
    if os.getenv("BUILDER_CAPTURE"):
        assert w.grab().save(os.environ["BUILDER_CAPTURE"])
    for row, value in enumerate(("fixed_zero", "periodic")):
        w.activate(row, 3)
        w.value.selectAll()
        QTest.keyClicks(w.value, value)
        assert not w.submit.isEnabled()
        w.apply.click()
        assert w.matrix.item(row, 3).text() == json.dumps(value)
    assert "effective_models" in w.diff.toPlainText()
    w.tabs.setCurrentIndex(2)
    w.source.setPlainText("broken: [")
    assert not w.submit.isEnabled() and not w.tabs.isTabEnabled(0)
    w.parse.click()
    assert not w.submit.isEnabled() and "stale" in w.summary.text()
    w.undo.click()
    assert w.submit.isEnabled()
    w.accept()
    doc = json.loads(water)
    del doc["links"]["fast/inlet"]
    w = Builder(home, Draft(binary, json.dumps(doc), True))
    w.show()
    app.processEvents()
    assert not w.submit.isEnabled()
    pos = w.errors.visualItemRect(w.errors.item(0)).center()
    QTest.mouseClick(w.errors.viewport(), Qt.LeftButton, pos=pos)
    app.processEvents()
    assert w.value.hasFocus() and w.key == ("links", "fast/inlet")
    QTest.keyClicks(w.value, "source/outlet")
    w.apply.click()
    assert w.submit.isEnabled()
    home.destination = lambda title: tmp / "queued-water"
    w.submit.click()
    assert not w.isVisible() and (tmp / "queued-water/journal.sqlite").exists()
    home.close()


# The scheduler pins the submitting interpreter. Keep the CLI on that same Python.
os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
with TemporaryDirectory() as folder:
    tmp = Path(folder)
    cli = Path(sys.argv[1]).resolve()
    prefix = cli.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", cli.parent, "--prefix", prefix],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    share = prefix / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    life = (share / "examples/life.yaml").read_text()
    water = (share / "sdk-templates/environment/recipe.json").read_text()
    (desktop if "--qt" in sys.argv else exercise)(tmp, prefix / "bin", life, water)
