"""UI13 installed expression workspace. Verify both directions against all 512 inputs."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def oracle(birth):
    def cell(mask):
        neighbors = (mask & ~16).bit_count()
        return neighbors == birth or bool(mask & 16) and neighbors == 2

    return "".join(str(int(cell(m))) for m in range(512))


def edit(draft, node, value):
    return Draft(engine, *replace_token(draft.source, draft.parsed, node, value))


def verify():
    draft = Draft(engine, source)
    assert draft.program["truth"] == oracle(3)
    assert (
        Draft(engine, draft.canonical).program["semantic_sha256"]
        == draft.program["semantic_sha256"]
    )
    changed = edit(draft, draft.output.children[0].children[1], 4)
    assert changed.source == source.replace("n}, 3", "n}, 4")
    assert changed.program["truth"] == oracle(4)
    assert len(changed.changes(draft.program)) == 252
    reversed_edit = edit(changed, changed.output.children[0].children[1], 3)
    assert reversed_edit.program == draft.program
    conjunction = edit(draft, draft.output, "all")
    assert conjunction.program["truth"] == "0" * 512
    assert conjunction.output.value == "all"
    reordered = edit(draft, draft.output.children[0], "lt")
    assert "lt: [" in reordered.source
    assert reordered.program["truth"] == "".join(
        str(int((m & ~16).bit_count() < 3)) for m in range(512)
    )
    assert "version" in changed.eligibility(draft.program, 1, 32)
    assert "authority" in draft.eligibility(draft.program, 0, 31)
    other = Draft(engine, source.replace("life.local", "other"))
    assert "ID" in other.eligibility(draft.program, 0, 32)
    bad = Draft(engine, source.replace("var: alive", "var: missing"))
    assert bad.program is None and "unbound variable" in bad.error
    assert bad.location and bad.problem.endswith("all/0")
    assert "operand type" in edit(draft, draft.output.children[0].children[0], "alive").error
    doc = json.loads(draft.canonical)
    doc["inputs"]["side"] = {"read": "neighbors.alive", "type": "bool", "index": 0}
    doc["emit"]["next.alive"] = {
        "select": [{"var": "side"}, {"not": [False]}, {"eq": [{"i32": -3}, {"i32": 3}]}]
    }
    side = Draft(engine, json.dumps(doc))
    assert side.program["truth"] == "01" * 256
    south = edit(side, side.bindings[-1], 7)
    assert south.program["truth"] == "0" * 256 + "1" * 256
    assert len(south.changes(side.program)) == 256
    doc["emit"]["next.alive"] = {"any": [{"var": "side"}, False, {"var": "alive"}]}
    multiple = Draft(engine, json.dumps(doc))
    assert multiple.output.expression() == doc["emit"]["next.alive"]
    try:
        Draft(engine, source, doc)
    except ValueError as exc:
        assert "Ambiguous" in str(exc)
    else:
        raise AssertionError("Accepted stale visual projection")


def desktop():
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from runtime.law_window import RuleLab
    from runtime.rule_workspace import Workspace
    from runtime.studio import Library
    from runtime.studio_window import STYLE, Home

    app = QApplication([])
    app.setStyleSheet(STYLE)
    home = Home(Library(tmp / "library", binary))
    lab = RuleLab(home)
    lab.show()

    def wait(w):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            app.processEvents()
            if not w.pending and (w is lab or not w.timer.isActive()):
                return
            time.sleep(0.01)
        raise AssertionError(w.status.text())

    wait(lab)
    original = lab.text.toPlainText()
    assert lab.history and lab.visual.isEnabled()

    # Exercise a real modal cancellation while the preview is outstanding.
    def cancel():
        active = app.activeModalWidget()
        active.source.setPlainText(original.replace("n}, 3", "n}, 5"))
        active.timer.stop()
        active.check()
        active.reject()

    QTimer.singleShot(0, cancel)
    lab.visual.click()
    app.processEvents()
    assert lab.text.toPlainText() == original and len(lab.history["branches"]) == 1
    edits = []

    def exercise(w):
        w.show()
        wait(w)
        assert w.draft and w.draft.program and not w.use.isEnabled(), w.status.text()
        w.source.setPlainText(original.replace("var: alive", "var: missing"))
        assert not w.tree.isEnabled() and not w.use.isEnabled()
        wait(w)
        assert w.jump.isVisible() and not w.use.isEnabled(), w.status.text()
        w.jump.click()
        assert w.source.textCursor().selectedText() == "missing"
        w.source.setPlainText(original.replace("n}, 3", "n}, 6"))
        w.timer.stop()
        w.check()
        w.source.setPlainText(original)
        wait(w)
        assert w.draft.source == original
        choice = w.tree.itemWidget(w.items["/emit/next.alive"], 1)
        choice.setCurrentIndex(1)
        choice.activated.emit(1)
        wait(w)
        assert w.draft.program["truth"] == "0" * 512
        w.undo.click()
        wait(w)
        assert w.draft.source == original
        w.bump.click()
        wait(w)
        assert w.use.isEnabled() and not w.changes, w.status.text()
        path = "/emit/next.alive/any/0/eq/1"
        field = w.tree.itemWidget(w.items[path], 1)
        assert field.text() == "3"
        w.source.moveCursor(w.source.textCursor().MoveOperation.Start)
        assert w.source.find("3")
        assert w.tree.currentItem() == w.items[path]
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, "4")
        assert not w.use.isEnabled()
        QTest.keyClick(field, Qt.Key_Return)
        wait(w)
        assert w.draft.program["truth"] == oracle(4), w.status.text()
        assert "252 of 512" in w.summary.text()
        assert "+      - {eq: [{var: n}, 4]}" in w.diff.toPlainText()
        case = w.mask
        w.next_change.click()
        assert w.mask != case and w.mask in w.changes
        w.cells[4].click()
        assert w.mask == w.changes[1] ^ 16
        w.undo.click()
        wait(w)
        assert w.draft.program["truth"] == oracle(3)
        w.redo.click()
        wait(w)
        assert w.draft.program["truth"] == oracle(4)
        app.processEvents()
        if os.getenv("UI13_CAPTURE"):
            assert w.grab().save(os.environ["UI13_CAPTURE"])
        edits.append(w.source.toPlainText())
        w.use.click()
        return w.result()

    with patch.object(Workspace, "exec", exercise):
        lab.workspace()
    assert lab.text.toPlainText() == edits[0] and lab.branch.count() == 1
    lab.apply.click()
    wait(lab)
    assert lab.branch.count() == 2, lab.status.text()
    result = lab.history["branches"][-1]
    assert result["tick"] == 12 and result["program"]["truth"] == oracle(4)
    assert result["bits"][0] == lab.history["branches"][0]["bits"][12]
    assert result["bits"][1] != lab.history["branches"][0]["bits"][13]
    lab.branch.setCurrentIndex(0)
    assert not lab.visual.isEnabled()
    lab.dirty = False
    lab.close()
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
    from runtime.laws import Laws
    from runtime.rule_editor import Draft, replace_token

    engine = Laws(binary)
    source = (
        "# Keep this note · Δ\n" + (prefix / "share/biosphere/sdk-templates/local.yaml").read_text()
    )
    verify()
    if "--qt" in sys.argv:
        desktop()
