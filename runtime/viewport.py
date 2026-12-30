"""Qt CPU rendering. Camera and layout state live only in the view."""

import math
from collections import OrderedDict, defaultdict

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
)

from .picking import graph_table, grid_stack, mask_tile, symbol_hit

TILE = 128
PINS = ("#007c70", "#cb6328", "#6154bd")


def palette(profile):
    if profile == "life":
        return [QColor(color).rgb() for color in ("#f6faf7", "#09796c")]
    stops = [(18, 41, 68), (15, 112, 128), (84, 191, 162), (254, 224, 119)]
    result = []
    for value in range(256):
        i = min(value // 85, 2)
        t = value / 85 - i
        result.append(
            QColor(*(round(a + (b - a) * t) for a, b in zip(stops[i], stops[i + 1]))).rgb()
        )
    return result


def layout(edges):
    nodes = list(dict.fromkeys(n for edge in edges for n in edge[1:]))

    def column(items, x, spacing, kind):
        return {
            (kind, n): QPointF(x, spacing * (i - (len(items) - 1) / 2)) for i, n in enumerate(items)
        }

    return {**column(nodes, -180, 48, "node"), **column([e[0] for e in edges], 180, 92, "edge")}


def depth(frame, point, scale, mode, overlay, positions, links):
    """Worker input owns the immutable frame and detached camera geometry."""
    if frame.profile != "hypergraph":
        return grid_stack(frame, point.x(), point.y(), mode, overlay)
    table = graph_table(frame, mode, overlay)
    hits = []
    for key, pos in reversed(positions.items()):
        if mode and key[0] == "edge":
            continue
        delta = point - pos
        if (
            key[0] == "node"
            and ("repeat", key[1]) in table
            and math.hypot(delta.x(), delta.y()) <= 24
        ):
            hits.append(table["repeat", key[1]])
        if symbol_hit(key[0], delta.x(), delta.y()):
            hits.append(table[key])
    stroke = QPainterPathStroker()
    stroke.setWidth(max(2, 6 / scale))
    for key, path in reversed(links.items()):
        delta = point - path.currentPosition()
        if (key[1] and math.hypot(delta.x(), delta.y()) <= 10) or stroke.createStroke(
            path
        ).contains(point):
            hits.append(table[key])
    return tuple(hits)


class Viewport(W.QWidget):
    layers = Signal(object)
    inspected = Signal(str)

    def __init__(self):
        super().__init__()
        self.frame = None
        self.picker = None
        self.overlay = False
        self.generation = 0
        self.source = None
        self.painted = None
        self.active_hit = None
        self.stack = ()
        self.ticket = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.finish_pick)
        self.links = {}
        self.tiles = OrderedDict()
        self.positions = {}
        self.selection = None
        self.mode = 0
        self.zoom = 1.0
        self.pan = QPointF()
        self.drag = None
        self.setMinimumSize(360, 280)
        self.setAccessibleName("Spatial viewport")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleDescription(
            "Arrow keys inspect cells or graph objects. Plus and minus zoom. Home resets the camera."
        )
        self.setCursor(Qt.OpenHandCursor)

    def invalidate(self):
        self.generation += 1
        self.active_hit = None
        if self.ticket:
            self.ticket[1].cancel()
            self.ticket = None
            self.timer.stop()
        if self.stack:
            self.stack = ()
            self.layers.emit(())
            self.describe()

    def stamp(self):
        return (
            self.generation,
            self.source,
            self.width(),
            self.height(),
            self.devicePixelRatioF(),
            self.pan.x(),
            self.pan.y(),
            self.zoom,
            self.mode,
            self.overlay,
        )

    def resizeEvent(self, event):
        self.invalidate()
        super().resizeEvent(event)

    def hideEvent(self, event):
        self.invalidate()
        super().hideEvent(event)

    def show_mask(self, on):
        self.overlay = on
        self.change(self.mode)

    def request_pick(self, pos):
        if not self.picker or not self.frame or self.painted != self.stamp():
            return
        if self.ticket:
            self.ticket[1].cancel()
        self.stack = ()
        self.active_hit = None
        self.layers.emit(())
        self.describe()
        future = self.picker.submit(
            depth,
            self.frame,
            self.world(pos),
            self.geometry_world()[1],
            self.mode,
            self.overlay,
            {k: QPointF(v) for k, v in self.positions.items()},
            {k: QPainterPath(v) for k, v in self.links.items()},
        )
        self.ticket = (self.stamp(), future)
        self.timer.start(12)

    def finish_pick(self):
        if not self.ticket or not self.ticket[1].done():
            return
        stamp, future = self.ticket
        self.timer.stop()
        self.ticket = None
        if stamp != self.stamp() or future.cancelled():
            return
        self.stack = future.result()
        self.layers.emit(self.stack)
        if self.stack:
            self.choose_layer(0)
        else:
            self.selection = None
            self.describe()
            self.update()

    def choose_layer(self, index):
        if 0 <= index < len(self.stack) and self.painted == self.stamp():
            hit = self.stack[index]
            self.active_hit = hit
            self.selection = hit.key
            self.describe()
            self.update()

    def display(self, frame, source=None):
        self.invalidate()
        if (
            source != self.source
            or not frame
            or not self.frame
            or (frame.profile, frame.width, frame.height)
            != (self.frame.profile, self.frame.width, self.frame.height)
        ):
            self.positions.clear()
            self.selection = None
        self.source = source
        self.frame = frame
        self.drag = None
        self.links.clear()
        self.tiles.clear()
        if frame and frame.profile == "hypergraph":
            self.positions = {k: self.positions.get(k, v) for k, v in layout(frame.edges).items()}
            if self.selection not in self.positions:
                self.selection = None
        if frame:
            self.colors = palette(frame.profile)
        self.describe()
        self.update()

    def change(self, mode):
        self.invalidate()
        self.mode = mode
        if mode and self.selection and self.selection[0] == "edge":
            self.selection = None
        self.tiles.clear()
        self.describe()
        self.update()

    def reset(self):
        self.invalidate()
        self.pan = QPointF()
        self.zoom = 1.0
        if self.frame and self.frame.profile == "hypergraph":
            self.positions = layout(self.frame.edges)
        self.update()

    def geometry_world(self):
        f = self.frame
        if f.profile == "hypergraph":
            height = max((abs(p.y()) for p in layout(f.edges).values()), default=0) * 2 + 90
            return QPointF(), min(self.width() / 550, self.height() / height) * self.zoom
        margin = 2 if f.periodic else 0
        return QPointF(f.width / 2, f.height / 2), min(
            (self.width() - 32) / (f.width + margin), (self.height() - 32) / (f.height + margin)
        ) * self.zoom

    def origin(self):
        return QPointF(self.width() / 2, self.height() / 2) + self.pan

    def world(self, point):
        center, scale = self.geometry_world()
        return center + (point - self.origin()) / scale

    def magnify(self, factor, anchor=None):
        self.invalidate()
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        level = max(0.2, min(128.0, self.zoom * factor))
        self.pan += (anchor - self.origin()) * (1 - level / self.zoom)
        self.zoom = level
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        if not self.frame:
            return super().keyPressEvent(event)
        if key in (Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus):
            self.magnify(0.8 if key == Qt.Key_Minus else 1.25)
            return
        if key == Qt.Key_Home:
            self.reset()
            return
        delta = {
            Qt.Key_Left: (-1, 0),
            Qt.Key_Right: (1, 0),
            Qt.Key_Up: (0, -1),
            Qt.Key_Down: (0, 1),
        }
        if key not in delta:
            return super().keyPressEvent(event)
        dx, dy = delta[key]
        self.invalidate()
        if self.frame.profile == "hypergraph":
            keys = [k for k in self.positions if not self.mode or k[0] == "node"]
            if not keys:
                return
            index = (
                (keys.index(self.selection) + dx + dy) % len(keys) if self.selection in keys else 0
            )
            self.selection = keys[index]
            point = self.positions[self.selection]
        else:
            x, y = self.selection or (0, 0)
            x = max(0, min(self.frame.width - 1, x + dx))
            y = max(0, min(self.frame.height - 1, y + dy))
            self.selection = x, y
            point = QPointF(x + 0.5, y + 0.5)
        center, scale = self.geometry_world()
        offset = (point - center) * scale + self.pan
        if abs(offset.x()) > self.width() / 2 - 12 or abs(offset.y()) > self.height() / 2 - 12:
            self.pan -= offset
        self.describe()
        self.update()

    def wheelEvent(self, event):
        self.magnify(1.25 if event.angleDelta().y() > 0 else 0.8, event.position())

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.request_pick(event.position())
            return
        if not self.frame or event.button() != Qt.LeftButton:
            return
        self.invalidate()
        self.drag = event.position()
        point = self.world(self.drag)
        if self.frame.profile == "hypergraph":
            self.selection = next(
                (
                    k
                    for k, p in reversed(self.positions.items())
                    if (not self.mode or k[0] == "node")
                    and symbol_hit(k[0], point.x() - p.x(), point.y() - p.y())
                ),
                None,
            )
        else:
            stack = grid_stack(self.frame, point.x(), point.y(), self.mode, False)
            self.selection = stack[0].key if stack else None
        self.setCursor(Qt.ClosedHandCursor)
        self.describe()
        self.update()

    def mouseMoveEvent(self, event):
        if self.drag is None or not self.frame:
            return
        self.invalidate()
        delta = event.position() - self.drag
        self.drag = event.position()
        if self.frame.profile == "hypergraph" and self.selection in self.positions:
            self.positions[self.selection] += delta / self.geometry_world()[1]
        else:
            self.pan += delta
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.OpenHandCursor)

    def describe(self):
        if not self.frame or self.selection is None:
            self.inspected.emit("Select a cell or graph object to inspect it.")
            return
        if self.frame.profile == "hypergraph":
            kind, key = self.selection
            text = self.frame.inspect(f"{kind} {key}")
        else:
            x, y = self.selection
            index = self.frame.tile(x, y, 1, 1, self.mode)[0]
            text = (
                self.frame.inspect(f"{x} {y}")
                + f"   ·   Base color   {QColor(self.colors[index]).name()}"
            )
        if self.active_hit:
            text += f"   ·   {self.active_hit.layer}"
            if self.active_hit.pin:
                text += f" {self.active_hit.pin}"
            text += f"   ·   {len(self.stack)} layer hits"
        self.setAccessibleDescription(text)
        self.inspected.emit(text)

    def paintEvent(self, _):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("#edf2ef"))
            if not self.frame:
                return
            center, scale = self.geometry_world()
            p.translate(self.origin())
            p.scale(scale, scale)
            p.translate(-center)
            if self.frame.profile == "hypergraph":
                self.graph(p)
            else:
                self.raster(p, scale)
            self.painted = self.stamp()
        finally:
            p.end()

    def image(self, x, y, mask=False):
        key = x, y, mask
        if key in self.tiles:
            self.tiles.move_to_end(key)
            return self.tiles[key]
        w, h = min(TILE, self.frame.width - x), min(TILE, self.frame.height - y)
        data = (
            mask_tile(self.frame, x, y, w, h, self.mode)
            if mask
            else self.frame.tile(x, y, w, h, self.mode)
        )
        image = QImage(data, w, h, w, QImage.Format_Indexed8).copy()
        image.setColorTable([0, QColor(154, 51, 189, 185).rgba()] if mask else self.colors)
        if len(self.tiles) >= 256:
            self.tiles.popitem(last=False)
        self.tiles[key] = image
        return image

    def raster(self, p, scale):
        w, h = self.frame.width, self.frame.height
        margin = int(self.frame.periodic)
        bounds = QRectF(-margin, -margin, w + 2 * margin, h + 2 * margin)
        p.setClipRect(bounds)
        visible = QRectF(
            self.world(QPointF()), self.world(QPointF(self.width(), self.height()))
        ).intersected(bounds)
        for ix in range(-margin, margin + 1):
            for iy in range(-margin, margin + 1):
                dx, dy = ix * w, iy * h
                rect = visible.translated(-dx, -dy).intersected(QRectF(0, 0, w, h))
                if rect.isEmpty():
                    continue
                p.setOpacity(0.45 if dx or dy else 1)
                for y in range(int(rect.top()) // TILE * TILE, math.ceil(rect.bottom()), TILE):
                    for x in range(int(rect.left()) // TILE * TILE, math.ceil(rect.right()), TILE):
                        p.drawImage(QPointF(x + dx, y + dy), self.image(x, y))
                        if self.overlay:
                            p.drawImage(QPointF(x + dx, y + dy), self.image(x, y, True))
        p.setOpacity(1)
        if scale >= 10:
            p.setPen(QPen(QColor(118, 157, 155, 94), 0))
            for x in range(int(visible.left()), math.ceil(visible.right()) + 1):
                p.drawLine(QPointF(x, visible.top()), QPointF(x, visible.bottom()))
            for y in range(int(visible.top()), math.ceil(visible.bottom()) + 1):
                p.drawLine(QPointF(visible.left(), y), QPointF(visible.right(), y))
        p.setPen(QPen(QColor("#17383a"), 1.5 / scale))
        p.drawRect(QRectF(0, 0, w, h))
        if self.selection is not None:
            p.setPen(QPen(QColor("#ed752d"), 3 / scale))
            p.drawRect(QRectF(*self.selection, 1, 1))

    def graph(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        self.links.clear()
        lanes = defaultdict(int)
        for eid, a, b, c in self.frame.edges:
            target = self.positions["edge", eid]
            if self.mode:
                key = tuple(sorted((a, c)))
                lane = lanes[key]
                lanes[key] += 1
                self.arrow(p, self.positions["node", a], self.positions["node", c], lane, eid)
                continue
            for i, node in enumerate((a, b, c)):
                source = self.positions["node", node]
                end = target + QPointF(-32, (i - 1) * 23)
                path = QPainterPath(source)
                path.cubicTo(source + QPointF(120, (i - 1) * 22), end - QPointF(100, 0), end)
                self.links[eid, i + 1] = path
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(PINS[i]), 2))
                p.drawPath(path)
                p.setBrush(QColor(PINS[i]))
                p.drawEllipse(end, 10, 10)
                p.setPen(Qt.white)
                p.drawText(QRectF(end.x() - 10, end.y() - 10, 20, 20), Qt.AlignCenter, str(i + 1))
        if self.active_hit and self.active_hit.key[0] == "edge":
            path = self.links.get((self.active_hit.key[1], self.active_hit.pin))
            if path:
                p.setPen(QPen(QColor("#fa832e"), 4))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        table = graph_table(self.frame, self.mode, self.overlay)
        for key, point in self.positions.items():
            node = key[0] == "node"
            if not node and self.mode:
                continue
            if node and ("repeat", key[1]) in table:
                p.setBrush(QColor("#9a33bd"))
                p.setPen(Qt.NoPen)
                p.drawEllipse(point, 24, 24)
            p.setPen(
                QPen(
                    QColor("#fa832e" if key == self.selection else "#164446"),
                    3 if key == self.selection else 1,
                )
            )
            p.setBrush(QColor("#fff" if node else "#164446"))
            rect = QRectF(point.x() - 19, point.y() - 19, 38, 38)
            if node:
                p.drawEllipse(rect)
            else:
                p.drawRoundedRect(rect, 5, 5)
            p.setPen(QColor("#164446") if node else Qt.white)
            p.drawText(rect, Qt.AlignCenter, str(key[1]))

    def arrow(self, p, start, end, lane, eid):
        path = QPainterPath(start)
        offset = 95 + lane * 48
        if start == end:
            path.cubicTo(start + QPointF(offset, -66), start + QPointF(offset, 66), end)
        else:
            path.quadTo((start + end) / 2 + QPointF(offset, 0), end)
        self.links[eid, 0] = path
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#08796b"), 2))
        p.drawPath(path)
        t = path.percentAtLength(max(0, path.length() - 20))
        tip = path.pointAtPercent(t)
        angle = math.radians(-path.angleAtPercent(t))
        p.setBrush(QColor("#08796b"))
        p.drawPolygon(
            QPolygonF(
                [tip]
                + [
                    tip - QPointF(math.cos(angle + d), math.sin(angle + d)) * 13
                    for d in (-0.45, 0.45)
                ]
            )
        )
        p.drawText(path.pointAtPercent(0.5), f" e{eid}")
