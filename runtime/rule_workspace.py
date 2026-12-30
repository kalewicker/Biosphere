"""Linked YAML, expression tree and frozen neighborhood comparison."""

from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)

from .builder import difference, pointer
from .desktop import dialog_body
from .laws import Laws
from .rule_editor import DIRECTIONS, Draft, Node, replace_token
from .studio import ERRORS
from .studio_window import button, label, line


class DiffColors(QSyntaxHighlighter):
    def highlightBlock(self, text):
        if text.startswith(("+", "-")):
            fmt = QTextCharFormat()
            added = text[0] == "+"
            fmt.setForeground(QColor("#09695d" if added else "#963e31"))
            fmt.setBackground(QColor("#dbf3e4" if added else "#fbe9e2"))
            self.setFormat(0, len(text), fmt)


class Workspace(W.QDialog):
    def __init__(self, lab):
        super().__init__(lab)
        self.setObjectName("base")
        self.setWindowTitle("Biosphere • Rule workspace")
        self.resize(1200, 720)
        self.engine = Laws(lab.binary)
        branches = lab.selected()["branches"]
        self.base = branches[-1]["program"]
        self.limit = branches[0]["instruction_limit"]
        self.highest = max(b["program"]["version"] for b in branches)
        self.original = lab.text.toPlainText()
        self.draft = None
        self.pending = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.check)
        self.revision = 0
        self.mask = 7

        shell = dialog_body(self)
        shell.setContentsMargins(20, 18, 20, 18)
        shell.setSpacing(12)
        header = line(shell)
        header.addWidget(label("Rule workspace", "title"))
        header.addStretch()
        header.addWidget(
            label(
                f"{self.base['id']}   /   v{self.base['version']}   ·   all cells   ·   exclusive   ·   first write at tick {lab.tick.value() + 1}",
                "muted",
            )
        )
        body = line(shell)
        left, middle, right = W.QVBoxLayout(), W.QVBoxLayout(), W.QVBoxLayout()
        for layout, weight in ((left, 4), (middle, 3), (right, 3)):
            body.addLayout(layout, weight)
        left.addWidget(label("Source   /   YAML", "section"))
        self.source = W.QPlainTextEdit()
        self.source.setAccessibleName("Editable rule source")
        self.source.setLineWrapMode(W.QPlainTextEdit.NoWrap)
        self.source.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        left.addWidget(self.source, 1)
        actions = line(left)
        self.undo = button("Undo", self.source.undo)
        self.redo = button("Redo", self.source.redo)
        for btn, signal in (
            (self.undo, self.source.undoAvailable),
            (self.redo, self.source.redoAvailable),
        ):
            actions.addWidget(btn)
            btn.setEnabled(False)
            signal.connect(btn.setEnabled)
        actions.addStretch()
        self.bump = button(f"Set v{self.highest + 1}", self.bump_version)
        actions.addWidget(self.bump)
        middle.addWidget(label("Expression tree", "section"))
        self.tree = W.QTreeWidget()
        self.tree.setAccessibleName("Bindings and ordered expression nodes")
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setIndentation(13)
        self.tree.setColumnWidth(0, 145)
        self.tree.setStyleSheet(
            "QTreeWidget{border:1px solid #cedbd6;background:white;} QTreeWidget::item{min-height:34px;} QComboBox,QLineEdit{padding:4px;background:#eff6f1;border:1px solid #d4e2db;border-radius:5px;}"
        )
        self.tree.itemClicked.connect(lambda item, col: self.locate(item.data(0, Qt.UserRole)))
        middle.addWidget(self.tree, 1)
        self.cost = label("", "muted", True)
        self.cost.setMinimumHeight(22)
        middle.addWidget(self.cost)
        middle.addWidget(
            label(
                "Select a node to find its source. Edit the YAML to add or remove operands.",
                "muted",
                True,
            )
        )

        right.addWidget(label("Frozen neighborhood", "section"))
        sample = line(right)
        pad = W.QGridLayout()
        pad.setSpacing(3)
        sample.addLayout(pad)
        self.cells = []
        for i in range(9):
            cell = button("", lambda i=i: self.show_mask(self.mask ^ (1 << i)))
            cell.setFixedSize(39, 39)
            cell.setCheckable(True)
            cell.setAccessibleName("Center" if i == 4 else DIRECTIONS[i - int(i > 4)])
            cell.setStyleSheet(
                "QPushButton{padding:0;color:#597274;background:white;} QPushButton:checked{background:#09695d;color:white;}"
                + (" QPushButton{border:2px solid #be7a30;}" if i == 4 else "")
            )
            pad.addWidget(cell, i // 3, i % 3)
            self.cells.append(cell)
        self.outcome = label("", "section", True)
        sample.addWidget(self.outcome, 1)
        self.summary = label("", "muted", True)
        self.summary.setMinimumHeight(36)
        right.addWidget(self.summary)
        self.next_change = button("Next changed case  →", self.advance)
        right.addWidget(self.next_change)
        right.addWidget(label("Changes from recorded rule", "section"))
        self.diff = W.QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setAccessibleName("Recorded to proposed rule diff")
        self.diff.setFont(self.source.font())
        self.colors = DiffColors(self.diff.document())
        right.addWidget(self.diff, 1)
        footer = line(shell)
        self.status = label("", "muted", True)
        footer.addWidget(self.status, 1)
        self.jump = button("Find error", self.find_error)
        footer.addWidget(self.jump)
        footer.addWidget(button("Cancel", self.reject))
        self.use = button("Use draft", self.accept, True)
        footer.addWidget(self.use)
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)
        self.source.cursorPositionChanged.connect(self.follow_source)
        self.source.textChanged.connect(self.changed)
        self.source.setPlainText(self.original)
        self.timer.start(0)

    def changed(self):
        self.revision += 1
        self.draft = None
        self.items = {}
        self.status.setText("Checking source and expression tree…")
        self.tree.setEnabled(False)
        self.use.setEnabled(False)
        self.bump.setEnabled(False)
        self.jump.hide()
        self.next_change.setEnabled(False)
        self.summary.clear()
        self.cost.clear()
        self.show_mask(self.mask)
        text = self.source.toPlainText()
        if len(text.encode()) > 16384:
            self.diff.setPlainText("Source exceeds 16 KiB")
        else:
            before = self.base["source"]
            diff = difference(before.removesuffix("\n") + "\n", text.removesuffix("\n") + "\n")
            self.diff.setPlainText(
                diff.replace("--- Imported", "--- Recorded", 1) or "No source changes"
            )
        self.timer.start(220)

    def check(self, proposal=None):
        if self.pending:
            self.timer.start(60)
            return
        revision = self.revision
        source, expected = proposal or (self.source.toPlainText(), None)
        self.pending = self.pool.submit(Draft, self.engine, source, expected)
        if proposal:
            self.tree.setEnabled(False)
            self.status.setText("Checking visual edit…")
            self.use.setEnabled(False)
            self.bump.setEnabled(False)

        def poll():
            if not self.pending.done():
                QTimer.singleShot(25, self, poll)
                return
            future, self.pending = self.pending, None
            if revision != self.revision:
                return
            try:
                draft = future.result()
            except ERRORS as exc:
                if proposal:
                    self.present(self.draft)
                else:
                    self.tree.clear()
                self.status.setText(str(exc)[:300])
                return
            if proposal:
                cursor = self.source.textCursor()
                cursor.select(QTextCursor.Document)
                cursor.insertText(source)
                self.timer.stop()
            self.present(draft)

        QTimer.singleShot(20, self, poll)

    def update_node(self, node, value):
        if not self.draft or self.pending or value == node.value:
            return
        try:
            self.check(replace_token(self.draft.source, self.draft.parsed, node, value))
        except ERRORS as exc:
            self.present(self.draft)
            self.status.setText(str(exc))

    def bump_version(self):
        self.update_node(
            Node(("version",), "Version", self.draft.program["version"]), self.highest + 1
        )

    def add_node(self, parent, node):
        row = W.QTreeWidgetItem(parent, [node.name])
        path = pointer(node.path)
        row.setData(0, Qt.UserRole, path)
        row.setToolTip(0, path)
        self.items[path] = row
        if node.choices and len(node.choices) > 1:
            field = W.QComboBox()
            for v in node.choices:
                name = DIRECTIONS[v] if node.path[-1] == "index" else str(v)
                field.addItem(name, v)
            field.setCurrentIndex(node.choices.index(node.value))
            field.activated.connect(lambda i: self.update_node(node, node.choices[i]))
        elif type(node.value) is int and not node.choices:
            field = W.QLineEdit(str(node.value))
            field.setMaxLength(11)
            field.textEdited.connect(lambda: self.use.setEnabled(False))

            def commit():
                try:
                    value = int(field.text())
                except ValueError:
                    field.setText(str(node.value))
                    self.changed()
                    self.status.setText("Enter a whole number. Original value restored.")
                    return
                field.setText(str(value))
                if value == node.value:
                    self.changed()
                else:
                    self.update_node(node, value)

            field.editingFinished.connect(commit)
        else:
            row.setText(1, str(node.value))
            field = None
        if field:
            field.setAccessibleName(path)
            self.tree.setItemWidget(row, 1, field)
        for child in node.children:
            self.add_node(row, child)

    def present(self, draft):
        self.draft = draft
        self.tree.clear()
        self.items = {}
        self.tree.setEnabled(True)
        if draft.error:
            self.status.setText(draft.error[:300])
            if draft.location:
                item = W.QTreeWidgetItem(
                    self.tree, ["Invalid node", f"Line {draft.location[1] + 1}"]
                )
                item.setData(0, Qt.UserRole, draft.problem)
                item.setToolTip(0, draft.problem)
                self.jump.show()
            return
        program = draft.program
        for title, nodes in (
            ("READ   /   inputs", draft.bindings),
            ("WRITE   /   next.alive", [draft.output]),
        ):
            group = W.QTreeWidgetItem(self.tree, [title])
            group.setFirstColumnSpanned(True)
            for node in nodes:
                self.add_node(group, node)
        self.tree.expandAll()
        self.changes = draft.changes(self.base)
        self.next_change.setEnabled(bool(self.changes))
        self.show_mask(self.changes[0] if self.changes else self.mask)
        relation = (
            "Identical program"
            if program["semantic_sha256"] == self.base["semantic_sha256"]
            else "Program changed"
        )
        self.summary.setText(f"{relation}\n{len(self.changes)} of 512 outputs changed")
        self.cost.setText(
            f"v{program['version']}   ·   {program['budget']['instructions']} / {draft.parsed['document']['limits']['instructions']} instructions   ·   1 write"
        )
        self.bump.setEnabled(program["version"] <= self.highest < 4294967295)
        issue = draft.eligibility(self.base, self.highest, self.limit)
        self.status.setText("Round trip verified   ·   " + (issue or "Ready to return to Rule lab"))
        self.use.setEnabled(not issue)

    def follow_source(self):
        if not self.draft or not self.draft.program or self.pending:
            return
        cursor = self.source.textCursor()
        cursor.setPosition(cursor.selectionStart())
        cursor.movePosition(QTextCursor.Start, QTextCursor.KeepAnchor)
        offset = len(cursor.selectedText().replace("\u2029", "\n").encode())
        locations = self.draft.parsed["locations"]
        # Start at the nearest token, then walk upward to its visual owner.
        path = max(
            (key for key in locations if locations[key][0] <= offset),
            key=lambda key: locations[key][0],
            default="",
        )
        while path and path not in self.items:
            path = path.rpartition("/")[0]
        self.tree.setCurrentItem(self.items.get(path))

    def locate(self, path):
        if self.draft and path:
            offset = self.draft.parsed["locations"][path][0]
            prefix = self.draft.source.encode()[:offset].decode()
            cursor = self.source.textCursor()
            cursor.setPosition(len(prefix.encode("utf-16-le")) // 2)
            cursor.select(QTextCursor.WordUnderCursor)
            self.source.setTextCursor(cursor)
            self.source.centerCursor()
            self.source.setFocus()

    def find_error(self):
        self.locate(
            self.draft.problem + "/var"
            if self.draft.problem + "/var" in self.draft.parsed["locations"]
            else self.draft.problem
        )

    def show_mask(self, mask):
        self.mask = mask
        for i, c in enumerate(self.cells):
            c.setChecked(bool(mask & (1 << i)))
            c.setText("●" if c.isChecked() else "·")
        if self.draft and self.draft.program:
            old = self.base["truth"][mask]
            new = self.draft.program["truth"][mask]
            state = (
                "preserved"
                if int(new) == (mask >> 4 & 1)
                else ("added" if new == "1" else "removed")
            )
            self.outcome.setText(
                f"Case {mask}\nRecorded  {old}\nDraft  {new}\n{state.capitalize()}"
            )
        else:
            self.outcome.setText("No preview")

    def advance(self):
        self.show_mask(next((x for x in self.changes if x > self.mask), self.changes[0]))

    def accept(self):
        if self.use.isEnabled() and self.draft and self.source.toPlainText() == self.draft.source:
            super().accept()

    def done(self, result):
        self.timer.stop()
        self.revision += 1
        self.pool.shutdown(wait=False)
        super().done(result)
