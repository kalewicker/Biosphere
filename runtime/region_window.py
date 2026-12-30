"""Life checkpoint editor. Drawing takes place in a private draft."""

import math
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QKeySequence, QPen, QShortcut

from . import regions
from .desktop import dialog_body
from .plan import encode
from .studio import ERRORS
from .studio_window import button, label, line, panel
from .viewport import Viewport

HINTS = {
    "rectangle": "Drag between opposite corners. Shift adds to the selection.",
    "lasso": "Draw around cells. Release to close the path. Shift adds to the selection.",
    "paint": "Drag to turn cells on. The brush radius is measured in cells.",
    "erase": "Drag to turn cells off. The brush radius is measured in cells.",
    "paste": "Place the top left corner of the copy. All selected cells replace their targets.",
    "move": "Place the top left corner of the selection. A move clears its source first.",
}


class Canvas(Viewport):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.points = []
        self.setCursor(Qt.CrossCursor)
        self.setAccessibleName("Life draft canvas")

    def point(self, event):
        pos = self.world(event.position())
        return math.floor(pos.x()), math.floor(pos.y())

    def mousePressEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self.drag = event.position()
        elif event.button() == Qt.LeftButton and self.editor.pending is None:
            self.add = bool(event.modifiers() & Qt.ShiftModifier)
            self.points = [self.point(event)]
            self.update()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += event.position() - self.drag
            self.drag = event.position()
        elif self.points:
            p = self.point(event)
            if self.points[-1] != p:
                if len(self.points) >= 2048:
                    self.points = []
                    self.editor.note.setText("Gesture too long. Try a shorter path.")
                else:
                    self.points.append(p)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self.drag = None
        elif self.points and event.button() == Qt.LeftButton:
            points, self.points = self.points, []
            if points[-1] != self.point(event):
                points.append(self.point(event))
            tool = self.editor.tool
            if tool == "rectangle":
                points = [points[0], points[-1]]
            if tool in ("paste", "move"):
                points = points[-1:]
            self.editor.preview(tool, points, self.add)
        self.update()

    def raster(self, p, scale):
        super().raster(p, scale)
        draft = self.editor.pending or self.editor.draft
        w = self.frame.width
        for mask, color in [
            (draft.changes, "#b76500"),
            (draft.selection, "#336ed1"),
            (draft.mask if self.editor.pending else (), "#cc4075"),
        ]:
            pen = QPen(QColor(color))
            pen.setWidthF(2 / scale)
            p.setPen(pen)
            fill = QColor(color)
            fill.setAlpha(48)
            p.setBrush(fill)
            for i in mask:
                p.drawRect(QRectF(i % w + 0.04, i // w + 0.04, 0.92, 0.92))
        if self.points:
            p.setPen(QPen(QColor("#cc4075"), 0))
            for x, y in self.points:
                p.drawRect(QRectF(x, y, 1, 1))


class Editor(W.QDialog):
    def __init__(self, parent, project, row, frame):
        super().__init__(parent)
        self.project, self.row = project, row
        self.draft = regions.Draft(frame)
        self.pending = None
        self.tool = "rectangle"
        self.setWindowTitle("Laboratory • Edit Life region")
        self.resize(1010, 700)
        self.setObjectName("base")
        shell = dialog_body(self)
        shell.setContentsMargins(22, 18, 22, 18)
        shell.setSpacing(12)
        heading = line(shell)
        heading.addWidget(label("Edit Life region", "title"))
        heading.addStretch()
        heading.addWidget(
            label(
                f"{row['treatment']}   ·   Tick {frame.tick}   ·   {'Periodic wrap' if frame.periodic else 'Fixed wall'}",
                "section",
            )
        )
        toolbar = line(shell)
        self.tools = {}
        for tool in HINTS:
            b = button(tool.title(), lambda k=tool: self.choose(k))
            b.setCheckable(True)
            b.setStyleSheet("QPushButton:checked {background:#09695d;color:white;}")
            toolbar.addWidget(b)
            self.tools[tool] = b
        self.copy = button("Copy", self.copy_cells)
        toolbar.addWidget(self.copy)
        toolbar.addStretch()
        toolbar.addWidget(label("Radius"))
        self.radius = W.QSpinBox()
        self.radius.setRange(0, 32)
        self.radius.setSuffix(" cells")
        self.radius.setAccessibleName("Brush radius")
        toolbar.addWidget(self.radius)
        main = line(shell)
        self.canvas = Canvas(self)
        main.addWidget(self.canvas, 3)
        col = panel(main, 1)
        col.addWidget(label("DRAFT", "tag"))
        self.summary = label("", "section", True)
        col.addWidget(self.summary)
        self.note = label("", "", True)
        col.addWidget(self.note)
        self.apply = button("Apply preview", self.commit, True)
        col.addWidget(self.apply)
        self.discard = button("Cancel preview", self.cancel)
        col.addWidget(self.discard)
        col.addStretch()
        col.addWidget(label("GESTURES", "tag"))
        self.history = W.QListWidget()
        self.history.setAccessibleName("Draft history")
        col.addWidget(self.history)
        self.undo = button("Undo", self.revert)
        col.addWidget(self.undo)
        footer = line(shell)
        footer.addWidget(
            label(
                "Blue selection   ·   Gold changes   ·   Pink preview\nWheel to zoom   ·   Middle drag to pan",
                "muted",
                True,
            ),
            1,
        )
        footer.addWidget(button("Reset view", self.canvas.reset))
        self.save = button("Save plan", self.export)
        self.queue = button("Queue fork", self.submit, True)
        footer.addWidget(self.save)
        footer.addWidget(self.queue)
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)
        for key, action in [
            (QKeySequence.Copy, self.copy.click),
            (QKeySequence.Paste, self.tools["paste"].click),
            (QKeySequence.Undo, self.undo.click),
            ("B", self.tools["paint"].click),
            ("X", self.tools["erase"].click),
            ("Return", self.apply.click),
        ]:
            QShortcut(QKeySequence(key), self).activated.connect(action)
        self.render()

    def choose(self, tool):
        self.tool = tool
        self.canvas.points = []
        self.render()

    def render(self):
        d = self.pending or self.draft
        self.canvas.display(d.image())
        self.summary.setText(f"{len(d.selection)} selected   ·   {len(d.changes)} changed")
        self.history.clear()
        for i, event in enumerate(self.draft.events):
            self.history.addItem(
                f"{i + 1}   {event['tool'].title()}   ·   {len(event['writes'])} cells"
            )
        self.history.scrollToBottom()
        ready = self.pending is None
        for tool, btn in self.tools.items():
            btn.setChecked(self.tool == tool)
            btn.setEnabled(
                ready
                and (tool != "move" or bool(d.selection))
                and (tool != "paste" or bool(d.clipboard))
            )
        self.radius.setEnabled(ready and self.tool in ("paint", "erase"))
        self.copy.setEnabled(ready and bool(d.selection))
        self.undo.setEnabled(not ready or bool(d.events))
        self.apply.setEnabled(not ready)
        self.discard.setEnabled(not ready)
        self.queue.setEnabled(ready and bool(d.changes))
        self.save.setEnabled(self.queue.isEnabled())
        if ready:
            self.note.setText(HINTS[self.tool])
        else:
            changes = sum(old != new for _, old, new in d.events[-1]["writes"])
            self.note.setText(
                f"{len(d.mask)} cells in footprint\n{changes} values will change\n{d.clipped} cells clipped\n{d.collisions} occupied targets"
            )

    def preview(self, tool, points, add=False):
        if self.pending is not None:
            return
        try:
            radius = self.radius.value() if tool in ("paint", "erase") else 0
            self.pending = self.draft.preview(
                tool, points, radius, add and tool in ("rectangle", "lasso")
            )
            self.render()
        except ERRORS as e:
            self.note.setText(str(e))

    def copy_cells(self):
        self.preview("copy", [])
        if self.pending:
            self.commit()
            self.choose("paste")

    def commit(self):
        if self.pending:
            self.draft, self.pending = self.pending, None
            self.render()

    def cancel(self):
        self.canvas.points = []
        self.pending = None
        self.render()

    def revert(self):
        if self.pending or self.canvas.points:
            self.cancel()
        elif self.draft.events:
            self.draft = regions.Draft.replay(self.draft.frame, self.draft.events[:-1])
            if self.tool in ("move", "paste"):
                self.tool = "rectangle"
            self.render()

    def export(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "Save a new fork plan", "region.json")
        if path:
            try:
                data = encode(self.draft.plan(self.row))
                with Path(path).open("x") as f:
                    f.write(data + "\n")
                self.note.setText("Saved a copy of the fork plan.")
            except ERRORS as e:
                self.note.setText(str(e))

    def submit(self):
        try:
            key = regions.submit(self.project, self.row, self.draft)
            self.parent().statusBar().showMessage(f"Fork {key} submitted. Check the queue in Home.")
            self.accept()
        except ERRORS as e:
            self.note.setText(str(e))

    def reject(self):
        if self.pending or self.canvas.points:
            self.cancel()
        elif (
            not self.draft.events
            or W.QMessageBox.question(
                self, "Discard draft", "Close this draft without queueing a fork?"
            )
            == W.QMessageBox.Yes
        ):
            super().reject()
