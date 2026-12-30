"""Studio environment wiring over the revisioned Builder draft."""

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen

from .process_graph import conflict, inspect_links
from .studio_window import button, label, line


class Canvas(W.QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumSize(640, 370)
        self.setMouseTracking(True)
        self.setAccessibleName("Process graph. Drag a circle to a square or use Connect ports.")
        self.drag = None
        self.hover = None
        self.cables = {}
        self.end = QPointF()
        self.points = {}

    def paintEvent(self, event):
        graph = self.editor
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#f4f8f6"))
        h, w = self.height(), self.width()
        card = min(280, w * 0.34)
        self.points = {}
        for i, (node, descriptor) in enumerate(graph.nodes.items()):
            keys = [k for k in graph.ports if k.startswith(node + "/")]
            height = 44 + 24 * len(keys)
            x = w - card - 26 if i else 26
            y = (h * (0.25 if i == 1 else 0.75 if i else 0.5)) - height / 2
            p.setPen(QColor("#bfd3cd"))
            p.setBrush(QColor("white"))
            p.drawRoundedRect(QRectF(x, y, card, height), 10, 10)
            f = p.font()
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#104f49"))
            p.drawText(
                QPointF(x + 14, y + 23),
                f"{node}    ·    every {descriptor['period']} tick"
                + ("s" if descriptor["period"] != 1 else ""),
            )
            f.setBold(False)
            p.setFont(f)
            for j, key in enumerate(keys):
                pos = QPointF(x if i else x + card, y + 42 + j * 24)
                self.points[key] = pos
                spec = graph.ports[key]
                p.setPen(QColor("#304945"))
                p.drawText(
                    QPointF(x + 15, pos.y() + 5),
                    f"{key.split('/')[1]}   ·   {spec['type']} / {spec['unit']}",
                )
        self.cables = {}
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        for dst, src in graph.links.items():
            if dst not in self.points or not isinstance(src, str) or src not in self.points:
                continue
            selected = dst == graph.target.currentText()
            if self.hover:
                origin = graph.links[self.hover].split("/")[0]
                target = self.hover.split("/")[0]
                selected = dst == self.hover or (
                    dst.split("/")[0] == origin and src.split("/")[0] == target
                )
            color = "#bb432a" if dst in graph.invalid else "#117467" if selected else "#749a94"
            pen = QPen(QColor(color), 3 if selected else 1.6)
            if graph.lags.get(dst, 1):
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            a, b = self.points[src], self.points[dst]
            path = QPainterPath(a)
            middle = (a.x() + b.x()) / 2
            path.cubicTo(middle, a.y(), middle, b.y(), b.x(), b.y())
            p.setBrush(Qt.NoBrush)
            self.cables[dst] = stroker.createStroke(path)
            p.drawPath(path)
        if self.drag:
            p.setPen(QPen(QColor("#0b7462"), 2))
            p.drawLine(self.points[self.drag], self.end)
        for key, pos in self.points.items():
            out = graph.ports[key]["output"]
            available = self.drag and not out and not conflict(graph.ports, self.drag, key, 1)
            color = "#b43820" if key in graph.invalid else "#08776a" if out else "#345d93"
            p.setPen(QPen(QColor(color), 2))
            p.setBrush(QColor("#f8d55a" if available else "white"))
            if out:
                p.drawEllipse(pos, 5, 5)
            else:
                p.drawRect(QRectF(pos.x() - 5, pos.y() - 5, 10, 10))
        p.end()

    def hit(self, pos):
        return next((k for k, v in self.points.items() if (pos - v).manhattanLength() < 15), None)

    def cable(self, pos):
        return next((dst for dst, path in self.cables.items() if path.contains(pos)), None)

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def mousePressEvent(self, event):
        key = self.hit(event.position())
        if key and self.editor.ports[key]["output"]:
            self.drag = key
            self.end = event.position()
            self.editor.source.setCurrentText(key)
        elif key:
            self.editor.target.setCurrentText(key)
            self.editor.pick()
        elif dst := self.cable(event.position()):
            self.editor.target.setCurrentText(dst)
            self.editor.pick()
            self.editor.lag.setFocus()
        self.update()

    def mouseMoveEvent(self, event):
        self.end = event.position()
        key = self.hit(self.end)
        hover = None if key or self.drag else self.cable(self.end)
        if hover != self.hover:
            self.hover = hover
            self.setToolTip(
                f"{self.editor.links[hover]} → {hover} · lag {self.editor.lags.get(hover, 1)}"
                if hover
                else ""
            )
            self.update()
        self.setCursor(Qt.PointingHandCursor if key or self.drag or hover else Qt.ArrowCursor)
        if self.drag:
            self.update()

    def mouseReleaseEvent(self, event):
        src, self.drag = self.drag, None
        dst = self.hit(event.position())
        if src and dst and not self.editor.ports[dst]["output"]:
            self.editor.target.setCurrentText(dst)
            self.editor.source.setCurrentText(src)
            self.editor.connect.click()
        self.update()


class Graph(W.QWidget):
    def __init__(self, builder):
        super().__init__()
        self.builder = builder
        draft = builder.draft
        self.nodes = draft.manifest["tasks"][0]["plugin"]["environment"]
        self.ports = draft.ports
        self.links, self.lags, self.invalid = {}, {}, set()
        layout = W.QVBoxLayout(self)
        layout.addWidget(
            label(
                "Drag output ○ to input □    ·    Solid = immediate    ·    Dashed = one tick",
                "muted",
            )
        )
        self.canvas = Canvas(self)
        layout.addWidget(self.canvas, 1)
        row = line(layout)
        self.source, self.target, self.lag = W.QComboBox(), W.QComboBox(), W.QComboBox()
        for box, title in [
            (self.source, "Output"),
            (self.target, "Input"),
            (self.lag, "Signal lag"),
        ]:
            box.setAccessibleName(title)
            row.addWidget(box, 1)
        self.source.addItems([k for k, v in self.ports.items() if v["output"]])
        self.target.addItems([k for k, v in self.ports.items() if not v["output"]])
        self.lag.addItems(["Immediate", "One tick"])
        self.connect = button(
            "Connect ports",
            lambda: builder.home.guard(lambda: self.apply(self.source.currentText())),
            True,
        )
        self.remove = button("Disconnect", lambda: builder.home.guard(lambda: self.apply(None)))
        row.addWidget(self.connect)
        row.addWidget(self.remove)
        self.info = label("", "muted", True)
        layout.addWidget(self.info)
        self.target.currentTextChanged.connect(self.pick)
        self.source.currentTextChanged.connect(self.preview)
        self.lag.currentIndexChanged.connect(self.preview)

    def refresh(self):
        self.canvas.hover = None
        self.canvas.cables = {}
        doc = self.builder.draft.document or {}
        self.links = doc.get("links", {})
        self.lags = doc.get("lags", {})
        valid = isinstance(self.links, dict) and isinstance(self.lags, dict)
        if not valid:
            self.links, self.lags = {}, {}
        self.setEnabled(valid)
        self.invalid = {
            path[1]
            for path, _ in self.builder.draft.issues
            if len(path) == 2 and path[0] == "links"
        }
        self.pick()

    def pick(self):
        dst = self.target.currentText()
        src = self.links.get(dst)
        if isinstance(src, str):
            self.source.setCurrentText(src)
        self.lag.setCurrentIndex(0 if self.lags.get(dst, 1) == 0 else 1)
        self.remove.setEnabled(dst in self.links)
        self.preview()

    def preview(self):
        src, dst = self.source.currentText(), self.target.currentText()
        lag = self.lag.currentIndex()
        issues, _ = inspect_links(self.ports, {**self.links, dst: src}, {**self.lags, dst: lag})
        reason = next(
            (message for path, message in issues if path[-1] == dst or "cycle" in message), ""
        )
        spec = self.ports[dst]
        policy = "proportional settlement" if spec["type"] == "resource" else "single writer"
        self.info.setText(
            reason
            or f"{spec['type']} / {spec['unit']}   ·   Scalar identity   ·   {policy}   ·   Every exchange"
        )
        self.info.setStyleSheet("color:#aa341f" if reason else "")
        self.canvas.update()

    def apply(self, source):
        self.builder.draft.wire(
            self.builder.revision, self.target.currentText(), source, self.lag.currentIndex()
        )
        self.builder.refresh()
