"""Render bounded CPU particle trajectories without treating array slots as identity."""

import json
import subprocess
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from .plan import require
from .studio import ERRORS
from .studio_window import button, label, line


class Domain(W.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setAccessibleName("Particle paths and selected body")
        self.setMinimumSize(390, 260)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#f3f7f6"))
        data = self.owner.data
        if not data:
            return
        p.setRenderHint(QPainter.Antialiasing)
        world = data["checkpoint"]["body"]["world"]
        w, h = world["extent"]
        scale = min((self.width() - 40) / w, (self.height() - 40) / h)
        box = QRectF(0, 0, w * scale, h * scale)
        box.moveCenter(QPointF(self.rect().center()))
        p.setPen(QPen(QColor("#667f83"), 1, Qt.DashLine if world["periodic"] else Qt.SolidLine))
        p.setBrush(QColor("white"))
        p.drawRect(box)
        p.setClipRect(box)

        def location(v):
            return QPointF(box.left() + scale * v[0], box.bottom() - scale * v[1])

        frames = data["frames"]
        tick = self.owner.tick.value()
        slot = self.owner.body.currentIndex()
        p.setPen(QPen(QColor("#bf733b"), 2))
        for i in range(max(0, tick - 32), tick):
            a, b = (frames[j]["positions"][slot] for j in (i, i + 1))
            if world["periodic"] and (abs(a[0] - b[0]) > w / 2 or abs(a[1] - b[1]) > h / 2):
                continue
            p.drawLine(location(a), location(b))
        for i, v in enumerate(frames[tick]["positions"]):
            r = max(2, scale * world["bodies"][i]["radius"])
            p.setPen(QPen(QColor("#274650"), 1))
            p.setBrush(QColor("#ee9950" if i == slot else "#238685"))
            p.drawEllipse(location(v), r, r)


class Particles(W.QWidget):
    def __init__(self, binary):
        super().__init__()
        self.binary = binary
        self.data = None
        layout = W.QVBoxLayout(self)
        bar = line(layout)
        bar.addWidget(button("Run seam example", self.demo, True))
        bar.addWidget(button("Run fixed-wall control", lambda: self.demo(True)))
        bar.addWidget(button("Open recipe", self.choose))
        bar.addStretch()
        bar.addWidget(label("Body ID"))
        self.body = W.QComboBox()
        self.body.setAccessibleName("Tracked particle ID")
        bar.addWidget(self.body)
        self.canvas = Domain(self)
        layout.addWidget(self.canvas, 1)
        self.tick = W.QSlider(Qt.Horizontal)
        self.tick.setAccessibleName("Particle tick")
        self.tick.setEnabled(False)
        layout.addWidget(self.tick)
        self.info = label(
            "Run a recipe to inspect a body and its recent path. Dashed walls wrap.", "muted", True
        )
        layout.addWidget(self.info)
        self.body.currentIndexChanged.connect(self.refresh)
        self.tick.valueChanged.connect(self.refresh)

    def choose(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "Particle recipe", filter="JSON (*.json)")
        if path:
            self.load(Path(path))

    def demo(self, control=False):
        name = "particles-null.json" if control else "particles.json"
        self.load(self.binary.parent / "share/biosphere/examples" / name)

    def load(self, path):
        try:
            proc = subprocess.run(
                [self.binary / "biosphere", "substrate", path],
                capture_output=True,
                timeout=20,
                check=False,
            )
            require(proc.returncode == 0, proc.stderr.decode(errors="replace")[:512])
            data = json.loads(proc.stdout)
            require(data["kind"] == "particle", "Choose a particle recipe")
            world = data["checkpoint"]["body"]["world"]
            require(
                all(1e-12 <= n <= 1e12 for n in world["extent"])
                and all(b["radius"] <= max(world["extent"]) for b in world["bodies"]),
                "Geometry outside display range",
            )
            self.data = None
            self.body.clear()
            self.body.addItems([str(i) for i in data["ids"]])
            self.tick.setRange(0, len(data["frames"]) - 1)
            self.tick.setValue(0)
            self.tick.setEnabled(True)
            self.data = data
            self.refresh()
        except ERRORS as exc:
            self.info.setText(f"Recipe rejected · {exc}")

    def refresh(self):
        if not self.data:
            return
        frame = self.data["frames"][self.tick.value()]
        x, y = frame["positions"][self.body.currentIndex()]
        pairs = (
            f"{frame['pairs']} nearby pairs before update" if "pairs" in frame else "Final state"
        )
        self.info.setText(
            f"Tick {frame['tick']}   ·   position ({x:.7g}, {y:.7g})   ·   {pairs}   ·   at most {self.data['estimate']['pair_checks_upper_bound']} pair checks per run"
        )
        self.canvas.update()
