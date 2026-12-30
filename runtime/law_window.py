"""Interactive branch editor for the local expression SDK."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase

from . import laws
from .desktop import dialog_body
from .museum import life_frame
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import Viewport


class RuleLab(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.setWindowTitle("Biosphere • Rule lab")
        self.setObjectName("base")
        self.resize(1120, 680)
        self.binary = home.library.binary
        self.history = None
        self.draft = None
        self.pending = None
        self.dirty = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        shell = dialog_body(self)
        shell.setContentsMargins(22, 18, 22, 18)
        top = line(shell)
        top.addWidget(label("Rule lab", "title"))
        top.addStretch()
        self.backend = W.QComboBox()
        self.backend.setAccessibleName("Required execution backend")
        self.backend.addItems(laws.TARGETS)
        top.addWidget(self.backend)
        self.new_button = button("New from files", self.new_history)
        top.addWidget(self.new_button)
        self.open_button = button("Open history", self.open_history)
        top.addWidget(self.open_button)
        self.save_button = button("Save history", self.save)
        top.addWidget(self.save_button)
        body = line(shell)
        editor = W.QVBoxLayout()
        body.addLayout(editor, 4)
        heading = line(editor)
        heading.addWidget(label("Rule   /   YAML", "section"), 1)
        self.visual = button("Visual editor", self.workspace)
        heading.addWidget(self.visual)
        self.text = W.QPlainTextEdit()
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.text.setAccessibleName("Rule source")
        self.text.setLineWrapMode(W.QPlainTextEdit.NoWrap)
        editor.addWidget(self.text, 1)
        editor.addWidget(
            label(
                "Increase version for each patch. The selected grid stays fixed until the next update.",
                "muted",
                True,
            )
        )
        edit = line(editor)
        self.undo = button("Reset draft", self.reset)
        self.apply = button("Fork with patch", lambda: self.fork(False), True)
        edit.addWidget(self.undo)
        edit.addStretch()
        edit.addWidget(self.apply)
        charts = W.QVBoxLayout()
        body.addLayout(charts, 6)
        self.branch = W.QComboBox()
        self.branch.setAccessibleName("Recorded history")
        self.branch.currentIndexChanged.connect(self.select)
        charts.addWidget(self.branch)
        panes = line(charts)
        self.views = []
        self.captions = []
        for title in ("Parent", "Selected"):
            layout = W.QVBoxLayout()
            panes.addLayout(layout, 1)
            caption = label(title, "section")
            layout.addWidget(caption)
            self.captions.append(caption)
            v = Viewport()
            v.setAccessibleName(title + " grid")
            v.setMinimumSize(210, 210)
            self.views.append(v)
            layout.addWidget(v, 1)
        self.details = label("", "muted", True)
        charts.addWidget(self.details)
        clock = line(charts)
        self.tick = W.QSpinBox()
        self.slider = W.QSlider(Qt.Horizontal)
        self.tick.setAccessibleName("Committed tick")
        self.slider.setAccessibleName("Recorded tick")
        self.tick.valueChanged.connect(self.slider.setValue)
        self.slider.valueChanged.connect(self.tick.setValue)
        self.tick.valueChanged.connect(self.display)
        clock.addWidget(label("Tick"))
        clock.addWidget(self.tick)
        clock.addWidget(self.slider, 1)
        controls = line(charts)
        self.version = W.QComboBox()
        self.version.setAccessibleName("Historical version")
        self.restore = button("Restore in fork", lambda: self.fork(True))
        self.replay = button("Replay from tick", self.verify)
        controls.addWidget(self.version, 1)
        controls.addWidget(self.restore)
        controls.addWidget(self.replay)
        self.status = label("", "muted", True)
        shell.addWidget(self.status)
        templates = self.binary / "sdk-templates"
        if not templates.exists():
            templates = self.binary.parent / "share/biosphere/sdk-templates"
        self.work(
            lambda engine: engine.start(
                (templates / "local.yaml").read_text(), (templates / "world.yaml").read_text()
            ),
            self.show_history,
        )

    def work(self, fn, done):
        self.setEnabled(False)
        self.status.setText("Verifying rule and trajectory…")
        self.pending = self.pool.submit(fn, laws.Laws(self.binary, self.backend.currentText()))

        def poll():
            if not self.pending.done():
                QTimer.singleShot(35, poll)
                return
            future, self.pending = self.pending, None
            self.setEnabled(True)
            try:
                done(future.result())
            except ERRORS as exc:
                self.status.setText(str(exc))
                if not self.history:
                    self.visual.setEnabled(False)
                    self.save_button.setEnabled(False)
                    self.apply.setEnabled(False)
                    self.restore.setEnabled(False)
                    self.replay.setEnabled(False)
                    self.undo.setEnabled(False)

        QTimer.singleShot(35, poll)

    def selected(self):
        return {
            **self.history,
            "branches": self.history["branches"][: self.branch.currentIndex() + 1],
        }

    def show_history(self, history):
        self.draft = None
        self.text.document().setModified(False)
        self.history = history
        self.branch.blockSignals(True)
        self.branch.clear()
        for i, row in enumerate(history["branches"]):
            self.branch.addItem(
                f"{i}   /   {row['action'].title()} at tick {row['tick']}   ·   v{row['program']['version']}   ·   {row['device']['backend']}   ·   {row['head'][:12]}"
            )
        self.branch.setCurrentIndex(self.branch.count() - 1)
        self.branch.blockSignals(False)
        self.save_button.setEnabled(True)
        self.select()
        self.status.setText("Verified   ·   " + history["branches"][-1]["head"])

    def select(self):
        if self.text.document().isModified():
            self.draft = self.text.toPlainText()
        branches = self.selected()["branches"]
        row = branches[-1]
        self.tick.setRange(0, row["stop"])
        self.slider.setRange(0, row["stop"])
        self.tick.setValue(row["tick"] + 1 if len(branches) > 1 else min(12, row["stop"] - 1))
        self.version.clear()
        for version in sorted(
            {b["program"]["version"] for b in branches[:-1]} - {row["program"]["version"]}
        ):
            self.version.addItem(f"Version {version}", version)
        self.text.setPlainText(row["program"]["source"])
        if len(branches) == len(self.history["branches"]) and self.draft is not None:
            self.text.setPlainText(self.draft)
            self.text.document().setModified(True)
        self.display()

    def reset(self):
        self.draft = None
        self.text.setPlainText(self.selected()["branches"][-1]["program"]["source"])

    def display(self):
        h = self.selected()
        rows = h["branches"]
        row = rows[-1]
        tick = self.tick.value()
        frames = []
        for i, name in enumerate(("Parent", "Selected")):
            path = h if i or len(rows) == 1 else {**h, "branches": rows[:-1]}
            state = laws.snapshot(path, tick)
            grid = state["grid"]
            frames.append(state["bits"])
            frame = life_frame(
                grid["width"],
                grid["height"],
                grid["boundary"] == "periodic",
                tick,
                bytes(int(v) for v in state["bits"]),
            )
            self.views[i].display(frame, state["branch"])
            self.captions[i].setText(
                f"{name if len(rows) > 1 else 'Original'}   ·   v{state['version']}   ·   {state['bits'].count('1')} live"
            )
        n = sum(a != b for a, b in zip(*frames, strict=True))
        allowed = (
            row["tick"] + int(len(rows) > 1) <= tick < row["stop"]
            and len(rows) < laws.MAX_BRANCHES
            and len(rows) == len(self.history["branches"])
        )
        self.visual.setEnabled(allowed and "owners" not in row)
        self.visual.setToolTip("Edit regional schedules in YAML" if "owners" in row else "")
        self.apply.setEnabled(allowed)
        self.restore.setEnabled(allowed and self.version.count() > 0)
        self.undo.setEnabled(allowed)
        self.text.setReadOnly(not allowed)
        self.replay.setEnabled(tick < row["stop"])
        hint = (
            f"Next write at tick {tick + 1}"
            if allowed
            else "Read only · select a later tick on the latest branch to edit"
        )
        active = laws.active(h, tick)
        if "owners" in active and tick < row["stop"]:
            owners = active["owners"][tick - active["tick"]]
            parts = [
                f"{name} × {count}"
                for index, name in enumerate(active["program"]["keys"])
                if (count := owners.count(format(index, "x")))
            ]
            hint += "\nRecorded owners for next update   ·   " + "   ·   ".join(parts)
        self.details.setText(f"{n} differing cells   /   {hint}")

    def workspace(self):
        from PySide6.QtGui import QTextCursor

        from .rule_workspace import Workspace

        dialog = Workspace(self)
        if dialog.exec():
            cursor = self.text.textCursor()
            cursor.select(QTextCursor.Document)
            cursor.insertText(dialog.draft.source)
            self.status.setText(
                "Draft verified. Fork with patch to commit it at the selected tick."
            )
        dialog.deleteLater()

    def fork(self, restore):
        source = None if restore else self.text.toPlainText()
        version = self.version.currentData() if restore else None
        tick = self.tick.value()

        def committed(h):
            self.dirty = True
            self.show_history(h)
            self.status.setText(
                "New branch verified. Save history to retain all versions and grids."
            )

        self.work(lambda engine: engine.fork(self.history, tick, source, version), committed)

    def verify(self):
        h, tick = self.selected(), self.tick.value()

        def done(result):
            self.status.setText(
                "Matched every recorded grid   /   "
                + "   ·   ".join(
                    f"v{t['version']} from {t['from']} to {t['until']}"
                    for t in result["transitions"]
                )
            )

        self.work(lambda engine: engine.replay(engine.verify(h), tick), done)

    def save(self):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Save to a new file", "history.json", "History (*.json)"
        )
        if path:
            try:
                laws.publish(Path(path), self.history)
                self.status.setText(f"Saved {path}")
                self.dirty = False
            except ERRORS as exc:
                self.status.setText(str(exc))

    def discard(self):
        return (
            not (self.dirty or self.text.document().isModified() or self.draft is not None)
            or W.QMessageBox.question(
                self, "Unsaved branches", "Discard unsaved branches and drafts?"
            )
            == W.QMessageBox.Yes
        )

    def new_history(self):
        rule, _ = W.QFileDialog.getOpenFileName(
            self, "Select transition rule", "", "YAML (*.yaml *.yml)"
        )
        if not rule:
            return
        world, _ = W.QFileDialog.getOpenFileName(
            self, "Select binary world", "", "World (*.yaml *.yml *.json)"
        )
        if world and self.discard():

            def created(h):
                self.dirty = True
                self.show_history(h)

            self.work(
                lambda engine: engine.start(laws.read(Path(rule)), laws.read(Path(world))), created
            )

    def open_history(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "Open verified history", "", "History (*.json)"
        )
        if path and self.discard():

            def opened(h):
                self.dirty = False
                self.show_history(h)

            self.work(lambda engine: engine.verify(laws.load(Path(path))), opened)

    def reject(self):
        if not self.pending and self.discard():
            self.pool.shutdown(wait=False)
            super().reject()
