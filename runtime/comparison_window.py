"""Linked Life comparison panes with independent camera and clock locks."""

from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut

from .comparison import ROLES, Comparison
from .desktop import dialog_body
from .plots import envelope
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import Viewport


class Pane(Viewport):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setMinimumSize(210, 180)

    def geometry_world(self):
        # Allow the same wrap margin in every pane, including fixed walls.
        f = self.frame
        scale = min(
            min((p.width() - 32) / (f.width + 2), (p.height() - 32) / (f.height + 2))
            for p in self.window.views
        )
        return QPointF(f.width / 2, f.height / 2), scale * self.zoom

    def magnify(self, factor, anchor=None):
        super().magnify(factor, anchor)
        self.window.link(self)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.window.link(self)


class Plot(W.QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setMinimumHeight(92)
        self.setAccessibleName("Live cells by tick. Dashed sham overlays control.")
        self.data = [window.model.counts(t) for t in window.model.ticks]
        self.maximum = max(max(row) for row in self.data)
        self.setMouseTracking(True)
        self.cache_width = None

    def mouseMoveEvent(self, event):
        last = len(self.data) - 1
        i = min(last, max(0, round((event.position().x() - 36) * last / max(1, self.width() - 64))))
        raw = "   ·   ".join(f"{name} {v}" for name, v in zip(ROLES, self.data[i], strict=True))
        self.setToolTip(f"Tick {self.window.model.start + i}   /   {raw}")

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width() - 64, self.height() - 32

        def x(i):
            return 36 + w * i / max(1, len(self.data) - 1)

        p.drawText(4, 15, str(self.maximum))
        p.drawText(4, h + 12, "0")
        p.drawText(32, h + 30, str(self.window.model.start))
        p.drawText(w + 28, h + 30, str(self.window.model.timeline.stop))
        pixels = max(1, round(w * self.devicePixelRatioF()))
        if self.cache_width != pixels:
            self.runs = [
                envelope(enumerate(channel), 0, len(self.data) - 1, pixels)
                for channel in zip(*self.data, strict=True)
            ]
            self.cache_width = pixels
        for j, color in enumerate(("#007c70", "#6154bd", "#cb6328")):
            p.setPen(QPen(QColor(color), 2, Qt.DashLine if j == 1 else Qt.SolidLine))
            for run in self.runs[j]:
                prev = None
                for i, value in run:
                    point = QPointF(x(i), 12 + h * (1 - value / max(1, self.maximum)))
                    if prev is not None:
                        p.drawLine(prev, point)
                    if len(run) == 1:
                        p.drawEllipse(point, 2, 2)
                    prev = point
            at = x(self.window.clocks[j].value() - self.window.model.start)
            p.setPen(QPen(QColor(color), 1, Qt.DotLine))
            p.drawLine(QPointF(at, 8), QPointF(at, h + 15))
        p.end()


class CompareWindow(W.QDialog):
    def __init__(self, lab, timeline, pin):
        super().__init__(lab)
        self.lab = lab
        self.setAttribute(Qt.WA_DeleteOnClose)
        model = self.model = Comparison(timeline, pin)
        self.resize(1040, 685)
        self.setWindowTitle("Compare Life branches")
        self.setObjectName("base")
        layout = dialog_body(self)
        header = line(layout)
        header.addWidget(label("Compare", "title"))
        kind = "Native E05" if model.fork else "Boundary replay · CPU sham"
        header.addWidget(
            label(f"{kind}   /   Pin {model.start}   /   Seed {lab.row['seed']}", "muted")
        )
        header.addStretch()
        self.lock_time = W.QCheckBox("Lock clocks")
        self.lock_view = W.QCheckBox("Lock cameras")
        for box in [self.lock_time, self.lock_view]:
            box.setChecked(True)
            header.addWidget(box)
        tools = line(layout)
        self.jumps = []
        for title, tick in [
            ("First count", model.count_change),
            ("First saved grid", model.grid_change),
        ]:
            jump = button(
                f"{title} · {tick if tick is not None else 'equal'}", lambda t=tick: self.sync(t)
            )
            jump.setEnabled(tick is not None)
            self.jumps.append(jump)
            tools.addWidget(jump)
        self.replay = button("Replay gaps", self.reconstruct, True)
        tools.addWidget(self.replay)
        tools.addStretch()
        self.undo = button("Undo in draft", self.edit)
        self.undo.setVisible(bool(model.fork))
        tools.addWidget(self.undo)
        if model.fork:
            QShortcut(QKeySequence.Undo, self).activated.connect(self.edit)
        tools.addWidget(button("Save comparison", self.export))
        self.views = []
        self.clocks = []
        self.labels = []
        self.replayed = set()
        worlds = line(layout)
        for i, role in enumerate(ROLES):
            column = W.QVBoxLayout()
            worlds.addLayout(column, 1)
            frame = model.initial[i]
            title = "Periodic" if frame.periodic else "Fixed wall"
            column.addWidget(label(f"{role.title()}   /   {title}", "section"))
            view = Pane(self)
            view.setAccessibleName(role + " grid")
            self.views.append(view)
            column.addWidget(view, 1)
            controls = line(column)
            clock = W.QSpinBox()
            clock.setRange(model.start, timeline.stop)
            clock.setPrefix("Tick ")
            clock.setAccessibleName(role + " tick")
            self.clocks.append(clock)
            controls.addWidget(clock)
            clock.valueChanged.connect(self.changed)
            controls.addStretch()
            for text, factor in (("−", 0.8), ("+", 1.25)):
                controls.addWidget(button(text, lambda v=view, f=factor: v.magnify(f)))
            controls.addWidget(button("Fit", lambda v=view: self.fit(v)))
            info = label("", "muted")
            self.labels.append(info)
            column.addWidget(info)
        layout.setStretchFactor(worlds, 1)
        self.status = label("", "section", True)
        layout.addWidget(self.status)
        self.sites = W.QPlainTextEdit()
        self.sites.setReadOnly(True)
        self.sites.setAccessibleName("Changed sites, control to intervention")
        self.sites.setFixedHeight(56)
        layout.addWidget(self.sites)
        layout.addWidget(
            label(
                "Live cells by tick    ·    Control (teal)    /    Sham (purple dashed)    /    Intervention (orange)",
                "muted",
            )
        )
        self.plot = Plot(self)
        layout.addWidget(self.plot)
        self.lock_time.toggled.connect(lambda on: on and self.sync(self.clocks[0].value()))
        self.lock_view.toggled.connect(lambda on: self.link(self.views[0]))
        self.sync(model.start)

    def fit(self, view):
        view.reset()
        self.link(view)

    def link(self, source):
        if self.lock_view.isChecked():
            for v in self.views:
                v.zoom, v.pan = source.zoom, QPointF(source.pan)
                v.update()

    def ticks(self):
        return [clock.value() for clock in self.clocks]

    def sync(self, tick):
        for clock in self.clocks:
            clock.blockSignals(True)
            clock.setValue(tick)
            clock.blockSignals(False)
        self.render()

    def changed(self, tick):
        if self.lock_time.isChecked():
            self.sync(tick)
        else:
            self.render()

    def reconstruct(self):
        self.replayed.update(t for t in self.ticks() if self.model.timeline.span(t))
        self.render()

    def render(self):
        ticks = self.ticks()
        self.replayed.intersection_update(ticks)
        self.plot.update()
        self.sites.clear()
        self.replay.setEnabled(False)
        for v, info in zip(self.views, self.labels, strict=True):
            v.display(None)
            info.clear()
        try:
            states = {t: self.model.frames(t, t in self.replayed) for t in set(ticks)}
            for i, t in enumerate(ticks):
                frames = states[t]
                if frames:
                    self.views[i].display(frames[i])
                    state = (
                        "Replayed"
                        if t in self.replayed or (i == 1 and not self.model.fork)
                        else "Recorded"
                    )
                else:
                    state = f"Gap · nearest {self.model.timeline.nearest(t)}"
                    if self.model.timeline.span(t):
                        self.replay.setEnabled(True)
                self.labels[i].setText(f"{self.model.counts(t)[i]} live   /   {state}")
            if len(states) > 1:
                self.status.setText("Align ticks to compare sites")
            elif not states[ticks[0]]:
                self.status.setText(
                    "Grid gap · replay required"
                    if self.replay.isEnabled()
                    else "Grid gap · replay unavailable"
                )
            else:
                n, sites = self.model.difference(states[ticks[0]])
                suffix = " · first 64 shown" if n > 64 else ""
                self.status.setText(
                    f"Tick {ticks[0]}   /   Sham matches control   /   {n} changed site{'s' if n != 1 else ''}{suffix}"
                )
                self.sites.setPlainText(
                    "     ".join(f"({x}, {y})   {a} → {b}" for x, y, a, b in sites)
                )
        except ERRORS as exc:
            self.status.setText(str(exc))

    def edit(self):
        from .region_window import Editor

        try:
            row, draft = self.model.undo(self.lab.library, self.lab.entry)
            editor = Editor(self.lab, self.lab.library.project(self.lab.entry), row, draft.frame)
            editor.setAttribute(Qt.WA_DeleteOnClose)
            editor.draft = draft
            editor.setWindowTitle("Undo in draft · branch from the original checkpoint")
            editor.render()
            editor.exec()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def export(self):
        name, _ = W.QFileDialog.getSaveFileName(
            self, "Save comparison", "comparison.json", "JSON (*.json)"
        )
        if name:
            try:
                self.model.save(Path(name), self.ticks(), self.replayed)
                self.status.setText("Comparison saved")
            except ERRORS as exc:
                self.status.setText(str(exc))
