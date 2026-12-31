"""Qt CPU slice and planar mesh viewer. All interaction state stays in the client."""

import math
from itertools import product
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from . import spatial
from .plan import ROOT
from .studio import ERRORS
from .studio_window import button, label, line


def color_at(fraction):
    return QColor.fromRgbF(0.12 + 0.8 * fraction, 0.38 + 0.52 * fraction, 0.57 - 0.25 * fraction)


class Canvas(W.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.drag = None
        self.cursor_point = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(420, 320)
        self.setAccessibleName(
            "Orthographic scene. Drag to rotate. Click or use arrows and Space to inspect."
        )

    def camera(self):
        w = self.owner
        return spatial.Camera(
            w.scene.bounds, self.width(), self.height(), w.yaw.value(), w.pitch.value()
        )

    def keyPressEvent(self, event):
        moves = {
            Qt.Key_Left: (-1, 0),
            Qt.Key_Right: (1, 0),
            Qt.Key_Up: (0, -1),
            Qt.Key_Down: (0, 1),
        }
        if not self.owner.scene or event.key() not in (*moves, Qt.Key_Space):
            return super().keyPressEvent(event)
        delta = 8 if event.modifiers() & Qt.ShiftModifier else 1
        point = self.cursor_point or QPointF(self.width() / 2, self.height() / 2)
        dx, dy = moves.get(event.key(), (0, 0))
        self.cursor_point = QPointF(
            max(0, min(self.width() - 1, point.x() + dx * delta)),
            max(0, min(self.height() - 1, point.y() + dy * delta)),
        )
        if event.key() == Qt.Key_Space:
            self.owner.pick(*self.cursor_point.toTuple())
        self.update()

    def mousePressEvent(self, event):
        self.cursor_point = None
        if event.button() == Qt.LeftButton and self.owner.scene:
            self.drag = event.position(), self.owner.yaw.value(), self.owner.pitch.value()

    def mouseMoveEvent(self, event):
        if self.drag:
            point, yaw, pitch = self.drag
            delta = event.position() - point
            if delta.manhattanLength() > 3:
                self.owner.yaw.setValue((yaw + round(delta.x()) + 180) % 360 - 180)
                self.owner.pitch.setValue(pitch - round(delta.y()))

    def mouseReleaseEvent(self, event):
        if self.drag and event.button() == Qt.LeftButton:
            point, *_ = self.drag
            self.drag = None
            if (event.position() - point).manhattanLength() <= 3:
                self.owner.pick(*event.position().toTuple())

    def paintEvent(self, event):
        w = self.owner
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#102c32"))
        if w.scene is None:
            painter.end()
            return
        painter.setRenderHint(QPainter.Antialiasing)
        cam = self.camera()

        def screen(v):
            return QPointF(*cam.project(v))

        axis = w.axis.currentIndex()
        volume = isinstance(w.scene, spatial.Volume)
        if volume:
            corners = {
                bits: screen(tuple(w.scene.bounds[b][i] for i, b in enumerate(bits)))
                for bits in product(range(2), repeat=3)
            }
            painter.setPen(QPen(QColor("#689393"), 1, Qt.DashLine))
            for bits, a in corners.items():
                for i in range(3):
                    if not bits[i]:
                        other = list(bits)
                        other[i] = 1
                        painter.drawLine(a, corners[tuple(other)])
            low, high = w.scene.extent
            for key, poly, value in w.scene.cells(axis, w.level.value()):
                if value is None:
                    color = QColor("#cc8291")
                else:
                    fraction = (value - low) / (high - low) if high > low else 0.5
                    color = color_at(fraction)
                painter.setPen(QPen(QColor("#183d42"), 1))
                painter.setBrush(color if value is not None else Qt.NoBrush)
                polygon = QPolygonF([screen(v) for v in poly])
                painter.drawPolygon(polygon)
                if value is None:
                    painter.setPen(QPen(color, 2))
                    painter.drawLine(polygon[0], polygon[2])
                    painter.drawLine(polygon[1], polygon[3])
            painter.setPen(QColor("#f5ffff"))
            labels = []
            for bits, a in corners.items():
                rect = QRectF(a.x() - 17, a.y() - 21, 34, 19)
                if any(rect.intersects(other) for other in labels):
                    rect.translate(0, 23)
                labels.append(rect)
                painter.fillRect(rect, QColor("#102c32"))
                painter.drawText(rect, Qt.AlignCenter, "".join(map(str, bits)))
            for i in range(120):
                painter.fillRect(
                    14 + i, self.height() - 18, 1, 7, color_at(i / 119 if high > low else 0.5)
                )
            painter.drawText(14, self.height() - 24, f"{low:g} – {high:g} {w.scene.units}")
        else:
            for key, face in enumerate(w.scene.faces):
                points = spatial.clipped(face.vertices, axis, w.limit())
                if not points:
                    continue
                painter.setPen(QPen(QColor("#ffe5c1" if face.mask else "#bcf2ef"), 2))
                painter.setBrush(
                    QColor("#c15049" if face.mask else ("#20867c" if key % 2 else "#307699"))
                )
                polygon = QPolygonF([screen(v) for v in points])
                painter.drawPolygon(polygon)
                if face.mask:
                    painter.drawText(polygon[0], "degenerate" if face.mask == 1 else "inverted")
                if w.normals.isChecked() and face.normal():
                    center = tuple(sum(c) / len(points) for c in zip(*points, strict=True))
                    height = face.normal() * math.dist(*w.scene.bounds) * 0.11
                    tip = screen((center[0], center[1], height))
                    painter.setPen(QPen(QColor("#ffcc65"), 2))
                    painter.drawLine(screen(center), tip)
                    painter.drawEllipse(tip, 2, 2)
        if w.hit:
            center = screen(w.hit["center" if volume else "point"])
            painter.setPen(QPen(QColor("#fff8e7"), 3))
            painter.setBrush(QColor("#db4b20"))
            painter.drawEllipse(center, 6, 6)
        if self.cursor_point is not None and self.hasFocus():
            painter.setPen(QPen(QColor("#fff8e7"), 2))
            for d in (QPointF(9, 0), QPointF(0, 9)):
                painter.drawLine(self.cursor_point - d, self.cursor_point + d)
        if abs(cam.normal[axis if volume else 2]) < 1e-8:
            painter.setPen(QColor("#ffcc65"))
            painter.drawText(15, 22, "Edge-on view   /   Rotate to inspect")
        painter.end()


class Spatial(W.QWidget):
    def __init__(self, binary=None):
        super().__init__()
        self.binary = binary
        self.scene = self.report = self.hit = None
        box = W.QVBoxLayout(self)
        head = line(box)
        head.addWidget(button("Open scene", self.choose, True))
        head.addWidget(button("Labeled cube", lambda: self.load(ROOT / "examples/volume.json")))
        head.addWidget(button("Pinned sheet", lambda: self.load(ROOT / "examples/mesh-sheet.json")))
        self.failed = W.QCheckBox("Rejected projection")
        head.addWidget(self.failed)
        head.addStretch()
        head.addWidget(button("Reset camera", self.reset))
        self.status = label("", "muted", True)
        box.addWidget(self.status)
        self.canvas = Canvas(self)
        box.addWidget(self.canvas, 1)
        controls = line(box)
        self.axis = W.QComboBox()
        self.axis.setAccessibleName("Slice or clip axis")
        controls.addWidget(self.axis)
        self.level = W.QSpinBox()
        self.level.setAccessibleName("Slice index or clip percentage")
        controls.addWidget(self.level)
        self.normals = W.QCheckBox("Normals")
        self.normals.setChecked(True)
        controls.addWidget(self.normals)
        self.yaw, self.pitch = W.QSpinBox(), W.QSpinBox()
        for field, name, bound in ((self.yaw, "Yaw", 180), (self.pitch, "Pitch", 90)):
            field.setRange(-bound, bound)
            field.setSuffix("°")
            field.setAccessibleName(name)
            controls.addWidget(label(name))
            controls.addWidget(field)
            field.valueChanged.connect(self.canvas.update)
        self.info = label("", "muted", True)
        box.addWidget(self.info)
        self.normals.toggled.connect(self.canvas.update)
        self.failed.toggled.connect(self.switch)
        self.axis.currentIndexChanged.connect(self.range)
        self.level.valueChanged.connect(self.clear)
        self.reset()
        self.load(ROOT / "examples/volume.json")

    def reset(self):
        self.yaw.setValue(32)
        self.pitch.setValue(34)

    def choose(self):
        path, _ = W.QFileDialog.getOpenFileName(
            self, "Open volume, mesh model or mesh report", "", "JSON (*.json)"
        )
        if path:
            self.load(Path(path))

    def load(self, path):
        self.scene = self.report = self.hit = None
        self.canvas.drag = None
        self.canvas.cursor_point = None
        self.failed.blockSignals(True)
        self.failed.setChecked(False)
        self.failed.setEnabled(False)
        self.failed.blockSignals(False)
        try:
            self.origin, source = spatial.load(path, self.binary)
            volume = isinstance(source, spatial.Volume)
            self.axis.blockSignals(True)
            self.axis.clear()
            self.axis.addItems(
                ["Slice X", "Slice Y", "Slice Z"] if volume else ["Clip X", "Clip Y"]
            )
            self.axis.setCurrentIndex(2 if volume else 0)
            self.axis.blockSignals(False)
            self.normals.setVisible(not volume)
            if volume:
                self.scene = source
                self.status.setText(
                    f"{self.origin}   /   {source.shape} XYZ   ·   {source.extent[0]:g} – {source.extent[1]:g} {source.units}   ·   Pink cross = missing   ·   {source.sha[:16]}"
                )
                self.range()
            else:
                self.report = source
                self.failed.setEnabled(bool(source["failure"]))
                self.switch()
        except ERRORS as exc:
            self.status.setText(str(exc))
            self.info.clear()
            self.canvas.update()

    def switch(self):
        if self.report:
            self.scene = spatial.Surface(self.report, self.failed.isChecked())
            bad = [i for i, f in enumerate(self.scene.faces) if f.mask]
            state = "Rejected" if self.scene.rejected else "Committed"
            flags = f"{len(bad)} flagged {bad[:8]}" if bad else "No flagged faces"
            self.status.setText(
                f"{self.origin}   ·   {state}   /   tick {self.scene.tick}   ·   {len(self.scene.faces)} faces   ·   {flags}   ·   {self.scene.sha[:16]}"
            )
            self.range()

    def range(self):
        if self.scene is None:
            return
        axis = self.axis.currentIndex()
        volume = isinstance(self.scene, spatial.Volume)
        self.level.setRange(0, self.scene.shape[axis] - 1 if volume else 100)
        self.level.setSuffix("" if volume else "%")
        self.level.setValue(self.scene.shape[axis] // 2 if volume else 100)
        self.clear()

    def limit(self):
        axis = self.axis.currentIndex()
        low, high = self.scene.bounds
        return (
            None
            if self.level.value() == 100
            else low[axis] + (high[axis] - low[axis]) * self.level.value() / 100
        )

    def clear(self):
        self.hit = None
        self.info.setText("Drag to rotate. Click to inspect the visible geometry.")
        self.canvas.update()

    def pick(self, x, y):
        volume = isinstance(self.scene, spatial.Volume)
        self.hit = self.scene.pick(
            self.canvas.camera(),
            x,
            y,
            self.axis.currentIndex(),
            self.level.value() if volume else self.limit(),
        )
        hit = self.hit
        if not hit:
            text = "No visible sample here."
        elif volume:
            text = (
                f"Voxel {hit['id']}   /   XYZ {hit['ijk']}   ·   depth {hit['depth']:g}   ·   "
                + ("Missing" if hit["value"] is None else f"{hit['value']} {hit['units']}")
            )
        else:
            weights = ", ".join(f"{w:.6g}" for w in hit["barycentric"])
            text = f"Face {hit['id']}   /   barycentric ({weights})   ·   normal Z {hit['normal']:+d}   ·   mask {hit['mask']}"
        self.info.setText(text)
        self.canvas.update()
