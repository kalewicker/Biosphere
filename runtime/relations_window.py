"""Studio inspection of recursive identities and archived event dependencies."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from . import relations, segments
from .desktop import dialog_body
from .particle_window import Particles
from .plan import require
from .spatial_window import Spatial
from .studio import ERRORS
from .studio_window import button, label, line
from .symbolic_window import Terms


class Recursive(W.QWidget):
    def __init__(self, binary):
        super().__init__()
        self.binary = binary
        self.report = None
        layout = W.QVBoxLayout(self)
        header = line(layout)
        header.addWidget(button("Open checkpoint folder", self.choose, True))
        header.addWidget(button("Run example", self.demo))
        header.addStretch()
        header.addWidget(label("Row budget"))
        self.cap = W.QSpinBox()
        self.cap.setRange(1, 4096)
        self.cap.setValue(128)
        self.cap.valueChanged.connect(self.reset)
        header.addWidget(self.cap)
        self.info = label(
            "Choose a BSRCRS01 folder containing state.bin and report.json.", "muted", True
        )
        layout.addWidget(self.info)
        self.tree = W.QTreeWidget()
        self.tree.setHeaderLabels(["Ordered references", "Generation", "Children", "Identity"])
        self.tree.header().setSectionResizeMode(0, W.QHeaderView.Stretch)
        self.tree.setColumnWidth(3, 235)
        self.tree.itemExpanded.connect(self.expand)
        self.tree.itemActivated.connect(self.jump)
        self.tree.setAlternatingRowColors(True)
        layout.addWidget(self.tree)
        self.status = label(
            "Expand a row to inspect children. Activate a cycle or shared reference to jump to its first occurrence.",
            "muted",
            True,
        )
        layout.addWidget(self.status)

    def choose(self):
        folder = W.QFileDialog.getExistingDirectory(self, "Recursive checkpoint")
        if folder:
            self.load(Path(folder))

    def demo(self):
        try:
            with TemporaryDirectory() as tmp:
                out = Path(tmp) / "example"
                spec = self.binary.parent / "share/biosphere/examples/recursive.json"
                result = subprocess.run(
                    [self.binary / "biosphere", "recursive", spec, out],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                require(result.returncode in (0, 1), "Recursive example failed")
                self.load(out)
        except ERRORS as exc:
            self.status.setText(str(exc))

    def load(self, root):
        self.tree.clear()
        self.report = None
        self.info.clear()
        try:
            self.report = relations.arena(root)
            r = self.report
            self.info.setText(
                f"{r['nodes']} nodes   /   Generation {r['generation']}   /   {r['stop_reason']}   ·   State {r['state_sha256'][:20]}"
            )
            self.reset()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def reset(self):
        if self.report:
            self.tree.clear()
            self.items = {}
            self.model = relations.Tree(self.report, self.cap.value())
            self.add(self.tree, (0,), "node")
            self.items[0].setExpanded(True)

    def add(self, parent, path, kind):
        slot = path[-1]
        links = relations.targets(slot, self.model.count)
        name = f"Slot {slot}"
        text = {"node": "Original", "cycle": "↩ Cycle · jump", "shared": "↗ Shared · jump"}[kind]
        item = W.QTreeWidgetItem(parent, [name, str(relations.epoch(slot)), str(len(links)), text])
        item.setData(0, Qt.UserRole, list(path))
        item.setToolTip(0, " → ".join(map(str, path)))
        if kind == "node":
            self.items[slot] = item
            if links:
                item.setChildIndicatorPolicy(W.QTreeWidgetItem.ShowIndicator)
        else:
            item.setForeground(3, QColor("#ac5019" if kind == "cycle" else "#08695d"))

    def expand(self, item):
        try:
            for path, kind in self.model.expand(tuple(item.data(0, Qt.UserRole))):
                self.add(item, path, kind)
            self.status.setText(
                f"{len(self.model.rows)} / {self.model.budget} rows   ·   {len(self.items)} unique nodes   ·   Activate a reference to jump to its original."
            )
        except ERRORS as exc:
            item.setExpanded(False)
            self.status.setText(str(exc))

    def jump(self, item):
        dest = self.items[item.data(0, Qt.UserRole)[-1]]
        self.tree.setCurrentItem(dest)
        self.tree.scrollToItem(dest)


class Lanes(W.QGraphicsView):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setScene(W.QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setMinimumSize(520, 260)
        self.setAccessibleName("Incoming dependencies and outgoing consumers")

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item and item.data(0):
            self.owner.goto(*item.data(0))
        else:
            super().mouseDoubleClickEvent(event)

    def draw(self, view):
        scene = self.scene()
        scene.clear()
        if not view:
            return
        height = max(len(view["inputs"]), len(view["outputs"]), 1) * 72
        center = height / 2 + 35
        for i, title in enumerate(["Inputs", "Focus", "Consumers"]):
            scene.addSimpleText(title).setPos(296 * i, 0)

        def box(x, y, record, focus=False):
            marker = "marker" in record
            color = "#ffedd3" if marker else "#d1eee3" if focus else "#ecf1f4"
            shape = scene.addRect(x, y - 29, 192, 58, QPen(QColor("#97b2ad")), QColor(color))
            text = (
                record["marker"]
                if marker
                else f"t {record['tick']} · #{record['index']}   {record['label'][:14]}"
            )
            note = scene.addSimpleText(text + "\n" + record["id"][:16])
            note.setPos(x + 7, y - 21)
            for item in (shape, note):
                item.setToolTip(record["id"])
                if not marker:
                    item.setData(0, [record["tick"], record["index"]])

        box(296, center, view["focus"], True)
        for side in ("inputs", "outputs"):
            incoming = side == "inputs"
            for i, record in enumerate(view[side]):
                y = center + (i - (len(view[side]) - 1) / 2) * 72
                box(0 if incoming else 592, y, record)
                a, b = (192, 296) if incoming else (488, 592)
                start, end = (y, center) if incoming else (center, y)
                pen = QPen(QColor("#ae551b" if "marker" in record else "#267165"), 1.6)
                if "marker" in record:
                    pen.setStyle(Qt.DashLine)
                bend = a + 56 if incoming else b - 56
                if incoming:
                    scene.addLine(a, start, bend, start, pen)
                    a = bend
                else:
                    scene.addLine(bend, end, b, end, pen)
                    b = bend
                line_item = scene.addLine(a, start, b, end, pen)
                line_item.setZValue(-1)
                tip = QPointF(b if incoming else 592, end)
                unit = QPointF(b - a, end - start) if incoming else QPointF(1, 0)
                unit /= unit.manhattanLength()
                normal = QPointF(-unit.y(), unit.x())
                scene.addPolygon(
                    QPolygonF([tip, tip - unit * 12 + normal * 5, tip - unit * 12 - normal * 5]),
                    QPen(Qt.NoPen),
                    pen.color(),
                )
                tag = scene.addSimpleText(" ".join(f"{k} ×{n}" for k, n in record["links"].items()))
                tag.setPos(194 if incoming else 590 - tag.boundingRect().width(), y - 21)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-6, -6, 6, 6))
        self.centerOn(392, center)


class Events(W.QWidget):
    def __init__(self, binary):
        super().__init__()
        self.binary = binary
        self.header = None
        self.tmp = None
        layout = W.QVBoxLayout(self)
        head = line(layout)
        head.addWidget(button("Open event recording", self.choose, True))
        head.addWidget(button("Run example", self.demo))
        head.addStretch()
        head.addWidget(label("Event index"))
        self.index = W.QSpinBox()
        self.index.setKeyboardTracking(False)
        self.index.valueChanged.connect(self.show_event)
        head.addWidget(self.index)
        self.info = label(
            "Open a project record SQLite archive. Only the recorded primary stream is shown.",
            "muted",
            True,
        )
        layout.addWidget(self.info)
        row = line(layout)
        self.ticks = W.QListWidget()
        self.ticks.setFixedWidth(178)
        self.ticks.currentRowChanged.connect(self.select)
        row.addWidget(self.ticks)
        self.lanes = Lanes(self)
        row.addWidget(self.lanes, 1)
        layout.setStretchFactor(row, 1)
        self.notice = label(
            "Double-click an event to follow a link. Dashed links stop at an unresolved or checkpoint input.",
            "section",
            True,
        )
        self.notice.setStyleSheet("color:#964711")
        layout.addWidget(self.notice)
        self.detail = W.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(146)
        layout.addWidget(self.detail)

    def choose(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "Event recording", "", "Event archive (*.sqlite);;All files (*)"
        )
        if path:
            self.load(Path(path))

    def demo(self):
        try:
            self.tmp = TemporaryDirectory()
            out = Path(self.tmp.name) / "example"
            spec = self.binary.parent / "share/biosphere/examples/hypergraph.yaml"
            cli = self.binary / "biosphere"
            subprocess.run([cli, "run", spec, out], capture_output=True, timeout=30, check=True)
            result = subprocess.run(
                [cli, "project", "record", out], capture_output=True, timeout=30, check=True
            )
            self.load(Path(json.loads(result.stdout)["path"]))
            self.index.setValue(1)
        except ERRORS as exc:
            self.notice.setText(str(exc))

    def load(self, path):
        self.header = None
        self.ticks.clear()
        self.info.clear()
        self.index.setEnabled(False)
        self.detail.clear()
        self.lanes.draw(None)
        try:
            h = segments.load(path)
            self.header = h
            self.path = path
            plan = h["plan"]
            self.info.setText(
                f"{plan.get('engine', 'Events')} · {h['status']} · {h['events']} events · head {h['head'][:16]}   /   Primary stream · double-click to follow a link"
            )
            self.notice.setText("   ·   ".join(relations.gaps(h)) or "No committed events")
            for s in h["segments"]:
                self.ticks.addItem(f"Tick {s['tick']}   ·   {s['events']} events")
            if h["segments"]:
                self.ticks.setCurrentRow(len(h["segments"]) - 1)
        except ERRORS as exc:
            self.notice.setText(str(exc))

    def goto(self, tick, index):
        self.ticks.blockSignals(True)
        self.ticks.setCurrentRow(tick - self.header["plan"]["start"])
        self.ticks.blockSignals(False)
        self.select(self.ticks.currentRow(), index)

    def select(self, row, index=0):
        if row >= 0 and self.header:
            count = self.header["segments"][row]["events"]
            self.index.blockSignals(True)
            self.index.setRange(0, max(0, count - 1))
            self.index.setEnabled(bool(count))
            self.index.setValue(index)
            self.index.blockSignals(False)
            self.show_event()

    def show_event(self):
        if not self.header:
            return
        self.lanes.draw(None)
        self.detail.clear()
        try:
            s = self.header["segments"][self.ticks.currentRow()]
            if not s["events"]:
                self.notice.setText(
                    "   ·   ".join([*relations.gaps(self.header), "No primary events at this tick"])
                )
                return
            view = relations.neighborhood(
                self.path, self.header["head"], s["tick"], self.index.value()
            )
            self.lanes.draw(view)
            self.notice.setText("   ·   ".join(view["notes"]))
            self.detail.setPlainText(json.dumps(view, indent=2))
        except ERRORS as exc:
            self.notice.setText(str(exc))


class Inspector(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.setObjectName("base")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Studio · References and events")
        self.resize(1080, 720)
        layout = dialog_body(self)
        layout.addWidget(label("Trace inspector", "title"))
        tabs = W.QTabWidget()
        layout.addWidget(tabs)
        self.recursive = Recursive(home.library.binary)
        self.events = Events(home.library.binary)
        tabs.addTab(self.recursive, "Recursive worlds")
        tabs.addTab(self.events, "Causal events")
        self.terms = Terms(home.library.binary)
        tabs.addTab(self.terms, "Symbolic terms")
        self.spatial = Spatial(home.library.binary)
        tabs.addTab(self.spatial, "Mesh and volume")
        self.particles = Particles(home.library.binary)
        tabs.addTab(self.particles, "Particles")
