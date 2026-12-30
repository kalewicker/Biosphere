"""Observer-free, local Life workspace with a view-only camera tracker."""

import math

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPen, QShortcut

from . import visual
from .desktop import dialog_body
from .region_window import Canvas
from .regions import Draft
from .studio import ERRORS
from .studio_window import STYLE, button, label, line
from .viewport import TILE, Viewport


class WatchCanvas(Canvas):
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.editor.tool == "follow":
                self.editor.track(self.point(event))
                return
            self.editor.pause()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.editor.header.isHidden():
            self.editor.panels(False)

    def geometry_world(self):
        center, scale = super().geometry_world()
        if self.editor.tracked:
            center = QPointF(*visual.center(self.frame, self.editor.tracked))
        return center, scale

    def raster(self, p, scale):
        if not self.editor.tracked:
            super().raster(p, scale)
            return
        if not self.frame.periodic:
            Viewport.raster(self, p, scale)
            return
        # Draw one world extent around the camera, continuing across either seam.
        center, _ = self.geometry_world()
        w, h = self.frame.width, self.frame.height
        box = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        p.setClipRect(box)
        for x in (-w, 0, w):
            for y in (-h, 0, h):
                for i in range(0, w, TILE):
                    for j in range(0, h, TILE):
                        p.drawImage(QPointF(x + i, y + j), self.image(i, j))
        if scale >= 10:
            p.setPen(QPen(QColor(118, 157, 155, 80), 0))
            for x in range(math.ceil(box.left()), math.ceil(box.right())):
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            for y in range(math.ceil(box.top()), math.ceil(box.bottom())):
                p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        p.setPen(QPen(QColor("#147564"), 1 / scale))
        p.drawRect(box)


class VisualWindow(W.QDialog):
    def __init__(self, parent, library, frame=None, source=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("base")
        self.setStyleSheet(STYLE)
        self.setWindowTitle("Visual Life · H toggles panels")
        self.resize(1030, 700)
        self.store = visual.Store(library)
        self.world = visual.World(frame or visual.glider(), source or {"starter": "glider"})
        self.dirty = False
        self.brush_layout = None
        self.tracked = set()
        self.pending = None
        self.tool = "follow"
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.shell = dialog_body(self)
        self.header = W.QWidget()
        self.shell.addWidget(self.header)
        bar = W.QHBoxLayout(self.header)
        bar.addWidget(label("Visual Life", "title"))
        self.clock = label("", "section")
        bar.addWidget(self.clock)
        bar.addStretch()
        self.run = button("Run", self.toggle, True)
        self.single = button("Step", self.advance)
        self.museum = button("Museum", self.show_museum)
        bar.addWidget(self.museum)
        bar.addWidget(self.run)
        bar.addWidget(self.single)
        self.speed = W.QSpinBox()
        self.speed.setAccessibleName("Target ticks per second")
        self.speed.setRange(1, 30)
        self.speed.setSuffix(" ticks/s")
        self.speed.setValue(6)
        self.speed.valueChanged.connect(lambda n: self.timer.setInterval(round(1000 / n)))
        bar.addWidget(self.speed)
        self.sidebar = W.QCheckBox("Tools")
        self.sidebar.setChecked(True)
        bar.addWidget(self.sidebar)
        bar.addWidget(button("Hide panels · H", lambda: self.panels(True)))
        main = line(self.shell)
        self.canvas = WatchCanvas(self)
        self.canvas.setAccessibleName("Life world · select a live cell to follow")
        main.addWidget(self.canvas, 1)
        self.side = W.QFrame()
        self.side.setObjectName("card")
        self.side.setFixedWidth(322)
        main.addWidget(self.side)
        self.sidebar.toggled.connect(self.side.setVisible)
        col = W.QVBoxLayout(self.side)
        col.setContentsMargins(15, 16, 15, 16)
        col.addWidget(label("CAMERA AND BRUSH", "tag"))
        tools = line(col)
        self.tools = {}
        for name in ("follow", "paint", "erase"):
            b = button(name.title(), lambda n=name: self.choose(n))
            b.setCheckable(True)
            b.setStyleSheet("QPushButton:checked {background:#09695d;color:white;}")
            tools.addWidget(b)
            self.tools[name] = b
        brush = line(col)
        self.radius = W.QSpinBox()
        self.radius.setAccessibleName("Radius in cells")
        self.radius.setRange(0, 32)
        self.radius.setPrefix("Radius ")
        brush.addWidget(self.radius)
        brush.addWidget(button("Fit", self.fit))
        self.note = label("", "muted", True)
        col.addWidget(self.note)
        confirm = line(col)
        self.apply = button("Apply stroke", self.commit, True)
        self.cancel = button("Cancel", self.discard)
        confirm.addWidget(self.apply)
        confirm.addWidget(self.cancel)
        col.addStretch()
        col.addWidget(label("LOCAL BOOKMARKS", "tag"))
        self.marks = W.QComboBox()
        self.marks.setAccessibleName("Saved worlds")
        self.marks.setMinimumContentsLength(10)
        self.marks.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        col.addWidget(self.marks)
        bookmarks = line(col)
        self.save = button("Bookmark", self.bookmark)
        self.load = button("Restore", self.restore)
        bookmarks.addWidget(self.save)
        bookmarks.addWidget(self.load)
        self.history = W.QListWidget()
        self.history.setAccessibleName("Applied edits")
        self.history.setMaximumHeight(105)
        col.addWidget(self.history)
        col.addWidget(label("OBSERVERS OFF", "tag"))
        col.addWidget(
            label(
                "Population history and growth are unknown. Rerun with instruments to measure them. Camera tracking is visual only.",
                "muted",
                True,
            )
        )
        self.footer = label(
            "Space   Run / pause      .   Step      F   Follow      B / X   Paint / erase      H   Panels      M   Bookmark      Middle drag   Pan",
            "muted",
        )
        self.shell.addWidget(self.footer)
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)
        for key, fn in [
            ("Space", self.toggle),
            (".", self.advance),
            ("B", lambda: self.choose("paint")),
            ("X", lambda: self.choose("erase")),
            ("F", lambda: self.choose("follow")),
            ("M", self.save.click),
            ("H", lambda: self.panels(not self.header.isHidden())),
            ("Return", self.commit),
        ]:
            QShortcut(key, self).activated.connect(fn)
        self.refresh_marks()
        self.choose("follow")
        self.render()

    def show_museum(self):
        from .museum_window import MuseumWindow

        self.pause()
        try:
            MuseumWindow(self, self.store.library, self).exec()
        except ERRORS as exc:
            self.message(str(exc))

    def panels(self, hidden):
        self.header.setVisible(not hidden)
        self.footer.setVisible(not hidden)
        self.side.setVisible(not hidden and self.sidebar.isChecked())
        self.shell.setContentsMargins(*([0] * 4 if hidden else [10] * 4))

    def message(self, text):
        self.panels(False)
        self.sidebar.setChecked(True)
        self.note.setText(text)

    def fit(self):
        self.tracked = set()
        self.canvas.reset()
        self.note.setText("Camera released. Select a live cell to follow.")

    def choose(self, tool):
        if self.pending or self.canvas.points:
            return
        self.tool = tool
        for name, b in self.tools.items():
            b.setChecked(name == tool)
        if tool != "follow":
            self.pause()
            if self.tracked:
                self.fit()
        self.note.setText(
            "Click a live pattern to follow. Fit releases the camera."
            if tool == "follow"
            else "Drag to preview. Return applies and Escape cancels."
        )

    def track(self, point):
        try:
            self.tracked = visual.component(self.world.frame, point)
            self.canvas.pan = QPointF()
            self.note.setText("Following connected pattern. Fit releases the camera.")
            self.canvas.update()
        except ERRORS as exc:
            self.message(str(exc))

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        elif not self.pending and not self.canvas.points:
            self.timer.start(round(1000 / self.speed.value()))
            self.run.setText("Pause")
            self.single.setEnabled(False)

    def pause(self):
        self.timer.stop()
        self.run.setText("Run")
        self.single.setEnabled(not self.pending)

    def advance(self):
        if self.pending or self.canvas.points:
            return
        before = self.world.frame
        self.world.advance()
        self.dirty = True
        if self.tracked:
            self.tracked = visual.successor(before, self.world.frame, self.tracked)
            if not self.tracked:
                self.pause()
                self.message("Tracking lost or ambiguous. Select a live pattern to continue.")
        self.display()

    def display(self):
        self.draft = Draft(self.world.frame)
        self.canvas.display(self.pending.image() if self.pending else self.world.frame)
        self.clock.setText(f"Tick {self.world.frame.tick}")

    def render(self):
        self.display()
        self.history.clear()
        for e in self.world.edits:
            event = e["event"]
            self.history.addItem(
                f"Tick {e['tick']}   ·   {event['tool']}   ·   {len(event['writes'])} sites"
            )
            self.history.item(self.history.count() - 1).setToolTip(event["mask_sha256"])
        self.history.scrollToBottom()
        for b in (
            self.museum,
            self.run,
            self.single,
            self.save,
            self.load,
            self.radius,
            *self.tools.values(),
        ):
            b.setEnabled(self.pending is None)
        self.load.setEnabled(not self.pending and self.marks.count() > 0)
        self.cancel.setEnabled(bool(self.pending))
        self.apply.setEnabled(bool(self.pending and self.pending.changes))

    def preview(self, tool, points, add=False):
        self.pause()
        try:
            self.pending = self.draft.preview(tool, points, self.radius.value())
            d = self.pending
            self.brush_layout = (self.header.isHidden(), self.sidebar.isChecked())
            self.message(
                f"{len(d.mask)} cells in footprint   ·   {len(d.changes)} changed   ·   {d.clipped} clipped"
            )
            self.render()
        except ERRORS as exc:
            self.message(str(exc))

    def restore_panels(self):
        if self.brush_layout:
            hidden, sidebar = self.brush_layout
            self.brush_layout = None
            self.sidebar.setChecked(sidebar)
            self.panels(hidden)

    def discard(self):
        self.canvas.points = []
        self.pending = None
        self.restore_panels()
        self.render()
        self.choose(self.tool)

    def commit(self):
        if not self.pending:
            return
        try:
            world = self.world.edited(self.pending)
            layout = self.layout_data()
            if self.brush_layout:
                layout["hidden"], layout["sidebar"] = self.brush_layout
            self.store.save(world, layout)
            self.restore_panels()
            self.world = world
            self.dirty = True
            self.pending = None
            self.refresh_marks()
            self.render()
            self.note.setText("Applied at this tick. Saved locally.")
        except ERRORS as exc:
            self.message(str(exc))

    def layout_data(self):
        return {
            "hidden": self.header.isHidden(),
            "sidebar": self.sidebar.isChecked(),
            "zoom": self.canvas.zoom,
            "pan": [self.canvas.pan.x(), self.canvas.pan.y()],
            "speed": self.speed.value(),
            "follow": list(min(self.tracked)) if self.tracked else None,
        }

    def refresh_marks(self, key=None):
        self.marks.clear()
        for uid, name in self.store.entries():
            self.marks.addItem(name, uid)
        if key:
            self.marks.setCurrentIndex(self.marks.findData(key))

    def bookmark(self):
        self.pause()
        name, ok = W.QInputDialog.getText(
            self,
            "Save visual bookmark",
            "Bookmark name",
            text=f"Life at tick {self.world.frame.tick}",
        )
        if ok:
            try:
                key = self.store.save(self.world, self.layout_data(), name)
                self.refresh_marks(key)
                self.load.setEnabled(True)
                self.note.setText("Bookmark saved with camera and edit history.")
            except ERRORS as exc:
                self.message(str(exc))

    def restore(self):
        self.pause()
        try:
            world, view = self.store.load(self.marks.currentData())
            tracked = visual.component(world.frame, view["follow"]) if view["follow"] else set()
            self.world = world
            self.dirty = False
            self.tracked = tracked
            self.canvas.pan = QPointF(*view["pan"])
            self.canvas.zoom = view["zoom"]
            self.speed.setValue(view["speed"])
            self.sidebar.setChecked(view["sidebar"])
            self.panels(view["hidden"])
            self.choose("follow")
            if tracked:
                self.note.setText("Following connected pattern. Fit releases the camera.")
            self.render()
        except ERRORS as exc:
            self.message(str(exc))

    def reject(self):
        if self.pending or self.canvas.points:
            self.discard()
        elif self.header.isHidden():
            self.panels(False)
        else:
            self.done(W.QDialog.Rejected)

    def done(self, result):
        self.pause()
        try:
            if self.dirty:
                self.store.save(self.world, self.layout_data())
        except ERRORS as exc:
            self.message(str(exc))
            return
        super().done(result)
