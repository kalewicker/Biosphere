"""Fixed-particle body authoring and scratch-world preview."""

from copy import deepcopy
from math import hypot

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

from . import organism as model
from .desktop import dialog_body
from .plan import digest, require
from .studio import ERRORS
from .studio_window import STYLE, button, label, line

LEGEND = {
    "Boundaries": "Particle outline",
    "Groups": "Proximity halo",
    "Weights": "− red   0 dotted   + teal",
    "Flux": "Gold → 1 water",
}
RING = [[5, 2], [7, 3], [8, 5], [7, 7], [5, 8], [3, 7], [2, 5], [3, 3]]


def paint(p, rect, parts, bonds, flux, layers, wide=False, selected=None):
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(rect, QColor("#f6f9f7"))
    nx, ny = (model.WIDTH, model.HEIGHT) if wide else (11, 11)
    scale = min(rect.width() / (nx + 1), rect.height() / (ny + 1))
    origin = rect.center() - QPointF((nx - 1) * scale / 2, (ny - 1) * scale / 2)

    def at(x, y):
        return origin + QPointF(x * scale, y * scale)

    p.setPen(QPen(QColor("#d2e0dc"), 2))
    for x in range(nx):
        for y in range(ny):
            p.drawPoint(at(x, y))
    pos = {k: at(*v["site"]) for k, v in parts.items()}
    r = scale * 0.33
    if "Groups" in layers:
        for i, group in enumerate(model.groups(parts)):
            c = QColor.fromHsv((165 + 97 * i) % 360, 100, 218, 95)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            for k in group:
                p.drawEllipse(pos[k], scale * 1.13, scale * 1.13)
    for a, b, w in bonds:
        signed = "Weights" in layers
        color = ["#b14243", "#637674", "#097360"][w + 1] if signed else "#9aaead"
        pen = QPen(QColor(color), 3 if signed else 1)
        if signed and not w:
            pen.setStyle(Qt.DotLine)
        p.setPen(pen)
        p.drawLine(pos[a], pos[b])
        if signed:
            center = (pos[a] + pos[b]) / 2
            p.setBrush(QColor("white"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(center, 8, 8)
            p.setPen(QColor(color))
            p.drawText(
                QRectF(center.x() - 9, center.y() - 9, 18, 18),
                Qt.AlignCenter,
                ["−", "0", "+"][w + 1],
            )
    for k, v in parts.items():
        p.setPen(
            QPen(QColor("#de8b24" if k == selected else "#214e4a"), 3 if k == selected else 1.5)
            if "Boundaries" in layers
            else Qt.NoPen
        )
        p.setBrush(QColor({"S": "#c3e6fc", "P": "#ffffff", "A": "#ffd8bd"}[v["role"]]))
        p.drawEllipse(pos[k], r, r)
        p.setPen(QColor("#153e40"))
        p.drawText(QRectF(pos[k].x() - 12, pos[k].y() - 10, 24, 20), Qt.AlignCenter, v["role"])
    if "Flux" in layers:
        p.setPen(QPen(QColor("#b97807"), 2.6))
        for a, b, _ in flux:
            start = pos[a] if a != "water" else pos[b] - QPointF(0, scale * 0.95)
            end = pos[b] if b != "water" else pos[a] + QPointF(0, scale * 0.95)
            vec = end - start
            unit = vec / hypot(vec.x(), vec.y())
            tip = end - unit * (r + 1 if b != "water" else 0)
            p.drawLine(start + unit * (r if a != "water" else 0), tip)
            for sign in (-1, 1):
                p.drawLine(tip, tip - unit * 7 + QPointF(-unit.y(), unit.x()) * 4 * sign)
    return origin, scale, pos


def picture(data):
    world = model.insert(model.blank(), data)
    image = QPixmap(460, 400)
    painter = QPainter(image)
    paint(painter, QRectF(image.rect()), world["particles"], world["bonds"], [], LEGEND)
    painter.end()
    return image


class Canvas(W.QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumSize(460, 385)
        self.setAccessibleName("Particle canvas")
        self.setMouseTracking(True)

    def paintEvent(self, event):
        e = self.editor
        parts, bonds = e.scene()
        layers = {k for k, v in e.layers.items() if v.isChecked()}
        p = QPainter(self)
        self.origin, self.scale, self.pos = paint(
            p,
            QRectF(self.rect()),
            parts,
            bonds,
            e.flux,
            layers,
            e.view == 2,
            e.selected if e.view == 0 else None,
        )
        p.end()

    def mousePressEvent(self, event):
        point = (event.position() - self.origin) / self.scale
        x, y = round(point.x()), round(point.y())
        if self.editor.view == 0 and 0 <= x <= 10 and 0 <= y <= 10:
            self.editor.guard(lambda: self.editor.place([x, y]))

    def mouseMoveEvent(self, event):
        for k, v in self.pos.items():
            if (event.position() - v).manhattanLength() < self.scale * 0.5:
                particle = self.editor.scene()[0].get(k)
                if not particle:
                    continue
                self.setToolTip(f"{k} · water {particle['store']} · {particle['site']}")
                return
        self.setToolTip("")


class Editor(W.QDialog):
    def __init__(self, parent, store, key=None):
        super().__init__(parent)
        self.store = store
        self.saved = key
        self.parent_key = key
        self.setStyleSheet(STYLE)
        self.setObjectName("base")
        self.setWindowTitle("Studio · Particle specimen")
        self.resize(1050, 740)
        self.body = {"points": [], "roles": [], "bonds": [], "stores": []}
        if key:
            data = store.get(key)
            self.body = dict(model.restore(data), stores=data["stores"])
        self.history = []
        self.selected = 0
        self.view = 0
        self.world = model.blank()
        self.flux = []
        self.layers = {}
        shell = dialog_body(self)
        shell.setContentsMargins(20, 18, 20, 18)
        head = line(shell)
        head.addWidget(label("Organism editor", "title"))
        head.addStretch()
        head.addWidget(label("FIXED PARTICLES    /    WATER", "tag"))
        self.name = W.QLineEdit(
            next(meta["name"] for uid, meta in store.entries() if uid == key)
            if key
            else "Water ring"
        )
        self.name.setAccessibleName("Specimen name")
        head.addWidget(self.name)
        self.save_button = button("Save specimen", lambda: self.guard(self.save), True)
        head.addWidget(self.save_button)
        row = line(shell)
        left = W.QVBoxLayout()
        row.addLayout(left, 3)
        tools = line(left)
        self.mode = W.QComboBox()
        self.mode.addItems(["Draw particles", "Join pair", "Inspect"])
        tools.addWidget(self.mode)
        for text, fn in [("Ring", self.ring), ("Undo", self.undo), ("Draft", self.draft)]:
            tools.addWidget(button(text, lambda f=fn: self.guard(f)))
        self.canvas = Canvas(self)
        left.addWidget(self.canvas, 1)
        grid = W.QGridLayout()
        left.addLayout(grid)
        for i, (layer, text) in enumerate(LEGEND.items()):
            check = W.QCheckBox(layer)
            check.setChecked(True)
            check.toggled.connect(lambda: self.canvas.update())
            self.layers[layer] = check
            grid.addWidget(check, i // 2, (i % 2) * 2)
            grid.addWidget(label(text, "muted"), i // 2, (i % 2) * 2 + 1)
        right = W.QVBoxLayout()
        row.addLayout(right, 2)
        tabs = W.QTabWidget()
        right.addWidget(tabs)
        form = W.QWidget()
        tabs.addTab(form, "Body")
        layout = W.QVBoxLayout(form)
        layout.addWidget(
            label(
                "Draw points to extend a chain. Join the last point to the first to close it.",
                "muted",
                True,
            )
        )
        self.point = W.QComboBox()
        self.point.currentIndexChanged.connect(self.pick)
        layout.addWidget(self.point)
        self.role = W.QComboBox()
        self.role.addItems(list(model.ROLES.values()))
        self.role.activated.connect(
            lambda i: self.guard(lambda: self.change("roles", list(model.ROLES)[i]))
        )
        layout.addWidget(self.role)
        stock = line(layout)
        stock.addWidget(label("Starting water · somatic"))
        self.amount = W.QSpinBox()
        self.amount.setRange(0, 16)
        self.amount.valueChanged.connect(lambda n: self.guard(lambda: self.change("stores", n)))
        stock.addWidget(self.amount)
        layout.addWidget(label("Bond · rest length", "tag"))
        self.edge = W.QComboBox()
        self.edge.currentIndexChanged.connect(self.pick_edge)
        layout.addWidget(self.edge)
        self.weight = W.QComboBox()
        self.weight.addItems(["−1   Inhibit", "0   Silent", "+1   Activate"])
        self.weight.activated.connect(lambda i: self.guard(lambda: self.set_weight(i - 1)))
        layout.addWidget(self.weight)
        layout.addStretch()
        genes = W.QWidget()
        tabs.addTab(genes, "Heredity")
        col = W.QVBoxLayout(genes)
        col.addWidget(
            label(
                "One locus per particle. S senses water, A releases it and P relays activity. Sites and signed bonds are inherited. Stores reset in offspring.",
                "muted",
                True,
            )
        )
        self.codes = W.QLineEdit()
        self.codes.setAccessibleName("Inherited roles")
        col.addWidget(self.codes)
        col.addWidget(button("Apply encoding", lambda: self.guard(self.apply_genes)))
        col.addWidget(
            button("Preview offspring", lambda: self.guard(lambda: self.preview(1, True)))
        )
        self.mapping = W.QPlainTextEdit()
        self.mapping.setReadOnly(True)
        col.addWidget(self.mapping)
        self.stage = label("", "section")
        right.addWidget(self.stage)
        preview = line(right)
        self.once = button("Preview 1", lambda: self.guard(lambda: self.preview(1)))
        preview.addWidget(self.once)
        preview.addWidget(button("Preview 8", lambda: self.guard(lambda: self.preview(8))))
        right.addWidget(label("Insert offset · world cells", "tag"))
        paste = line(right)
        self.dx, self.dy = W.QSpinBox(), W.QSpinBox()
        self.dx.setRange(0, 23)
        self.dy.setRange(0, 11)
        paste.addWidget(self.dx)
        paste.addWidget(self.dy)
        self.paste = button("Insert copy", lambda: self.guard(self.insert), True)
        paste.addWidget(self.paste)
        right.addWidget(button("Advance target", lambda: self.guard(self.advance)))
        self.replay = button("Replay last insertion", lambda: self.guard(self.reopen))
        right.addWidget(self.replay)
        self.status = label("", "muted", True)
        shell.addWidget(self.status)
        self.refresh()

    def guard(self, fn):
        try:
            fn()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def scene(self):
        if self.view:
            world = self.scratch if self.view == 1 else self.world
            return world["particles"], world["bonds"]
        return {
            i: {"site": site, "role": self.body["roles"][i], "store": self.body["stores"][i]}
            for i, site in enumerate(self.body["points"])
        }, self.body["bonds"]

    def commit(self, body):
        self.history.append(self.body)
        self.history = self.history[-64:]
        self.body = body
        self.saved = None
        self.refresh()

    def place(self, site):
        b = deepcopy(self.body)
        pts = b["points"]
        if site in pts:
            k = pts.index(site)
            if self.mode.currentIndex() == 1 and k != self.selected:
                i, j = sorted((self.selected, k))
                require(not any(x == i and y == j for x, y, _ in b["bonds"]), "Bond already exists")
                b["bonds"].append([i, j, 1])
                b["bonds"].sort()
                self.selected = k
                self.commit(b)
            else:
                self.point.setCurrentIndex(k)
        elif self.mode.currentIndex() == 0:
            k = len(pts)
            require(k < 32, "Particle limit reached")
            if k:
                b["bonds"].append([self.selected, k, 1])
            pts.append(site)
            b["roles"].append("P")
            b["stores"].append(0)
            self.selected = k
            self.commit(b)

    def ring(self):
        self.selected = 0
        self.commit(
            {
                "points": deepcopy(RING),
                "roles": list("SPAPPPPP"),
                "stores": [6] + [0] * 7,
                "bonds": sorted([[i, i + 1, 1] for i in range(7)] + [[0, 7, -1]]),
            }
        )

    def change(self, key, value):
        b = deepcopy(self.body)
        b[key][self.selected] = value
        self.commit(b)

    def set_weight(self, value):
        b = deepcopy(self.body)
        b["bonds"][self.edge.currentIndex()][2] = value
        self.commit(b)

    def apply_genes(self):
        codes = self.codes.text()
        require(
            len(codes) == len(self.body["points"]) and set(codes) <= model.ROLES.keys(),
            "Use one S, A or P per particle",
        )
        b = deepcopy(self.body)
        b["roles"] = list(codes)
        model.specimen(**b)
        self.commit(b)

    def undo(self):
        require(self.history, "No earlier edit")
        self.body = self.history.pop()
        self.saved = None
        self.refresh()

    def draft(self):
        self.view = 0
        self.flux = []
        self.stage.setText("Draft · local coordinates")
        self.status.setText(
            f"{len(self.body['points'])} particles · {len(self.body['bonds'])} bonds"
        )
        self.canvas.update()

    def refresh(self):
        self.draft()
        self.replay.setEnabled(bool(self.saved and not self.world["events"] and self.last_record()))
        pts = self.body["points"]
        self.selected = min(self.selected, max(0, len(pts) - 1))
        self.point.blockSignals(True)
        self.point.clear()
        self.point.addItems([f"p{i}    ({x}, {y})" for i, (x, y) in enumerate(pts)])
        self.point.setCurrentIndex(self.selected)
        self.point.blockSignals(False)
        self.pick(self.selected)
        idx = max(0, self.edge.currentIndex())
        self.edge.clear()
        for i, j, _ in self.body["bonds"]:
            x, y = pts[i]
            u, v = pts[j]
            self.edge.addItem(f"p{i} — p{j}   ·   {hypot(x - u, y - v):.2f}")
        self.edge.setCurrentIndex(min(idx, self.edge.count() - 1))
        self.weight.setEnabled(bool(self.edge.count()))
        self.codes.setText("".join(self.body["roles"]))
        self.mapping.setPlainText(
            "\n".join(
                f"{i} → p{i}   {model.ROLES[r]}   {pts[i]}"
                for i, r in enumerate(self.body["roles"])
            )
        )
        try:
            model.specimen(**self.body)
            self.status.setText("Connected · ready to preview")
        except ValueError as exc:
            self.status.setText(str(exc))

    def pick(self, i):
        self.role.setEnabled(bool(self.body["points"]))
        self.amount.setEnabled(self.role.isEnabled())
        if self.role.isEnabled() and i >= 0:
            self.selected = i
            self.role.setCurrentIndex(list(model.ROLES).index(self.body["roles"][i]))
            self.amount.blockSignals(True)
            self.amount.setValue(self.body["stores"][i])
            self.amount.blockSignals(False)
            self.canvas.update()

    def pick_edge(self, i):
        if i >= 0:
            self.weight.setCurrentIndex(self.body["bonds"][i][2] + 1)

    def data(self):
        require(self.codes.text() == "".join(self.body["roles"]), "Apply heredity edits first")
        return model.specimen(**self.body)

    def last_record(self):
        return next(
            (
                item["details"]
                for item in self.store.history(self.saved)
                if item["status"] == "inserted"
            ),
            None,
        )

    def reopen(self):
        require(not self.world["events"], "Target occupied")
        self.world = model.replay(self.data(), self.last_record())
        self.show_target([])

    def preview(self, n, child=False):
        data = self.data()
        w = model.insert(model.blank(), model.offspring(data) if child else data)
        moved = 0
        for _ in range(n):
            w, self.flux = model.advance(w)
            moved += sum(v for _, _, v in self.flux)
        self.scratch = w
        self.view = 1
        self.stage.setText(f"{'Offspring' if child else 'Scratch'} · tick {n}")
        self.status.setText(
            f"{moved} water units exchanged · residual 0 · {len(model.groups(w['particles']))} inferred groups"
        )
        self.canvas.update()

    def save(self):
        self.saved = self.store.add(self.name.text(), self.data(), parent=self.parent_key)
        self.parent_key = self.saved
        self.replay.setEnabled(False)
        self.status.setText("Saved to Museum · " + self.saved[:12])

    def insert(self):
        data = self.data()
        offset = [self.dx.value(), self.dy.value()]
        try:
            w = model.insert(self.world, data, *offset)
        except ValueError as exc:
            if self.saved:
                self.store.record(
                    self.saved,
                    "rejected",
                    {
                        "offset": offset,
                        "tick": self.world["tick"],
                        "world_sha256": digest(self.world),
                        "reason": str(exc),
                    },
                )
            raise
        require(model.reconstruct(w["events"], w["tick"]) == w, "Target replay mismatch")
        if not self.saved:
            self.save()
        self.store.record(
            self.saved,
            "inserted",
            {"events": w["events"], "tick": w["tick"], "world_sha256": digest(w)},
        )
        self.world = w
        self.show_target([])

    def advance(self):
        require(self.world["events"], "Insert a specimen first")
        self.world, flux = model.advance(self.world)
        self.show_target(flux)

    def show_target(self, flux):
        self.replay.setEnabled(False)
        self.view = 2
        self.flux = flux
        self.stage.setText(f"Target · tick {self.world['tick']}")
        self.status.setText(
            f"{len(self.world['events'])} insertions · {len(self.world['particles'])} particles · {len(flux)} transfers"
        )
        self.canvas.update()
