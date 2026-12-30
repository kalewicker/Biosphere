"""Studio Atlas for the local Life collection."""

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from . import atlas, museum
from .desktop import dialog_body
from .museum_window import MuseumWindow
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import Viewport


class Map(W.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.points = {}
        self.path = []
        self.setMinimumSize(370, 280)
        self.setAccessibleName("Life descriptor map")

    def paintEvent(self, event):
        a = self.owner
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#ffffff"))
        axes = a.axes.currentText()
        data = atlas.project(a.fit, axes)
        w, h = self.width(), self.height()
        x, y = [list(atlas.FEATURES)[i] for i in atlas.MAPS[axes]]
        p.setPen(QColor("#50686a"))
        p.drawText(12, 21, y + " ↑")
        p.drawText(w - 110, h - 12, x + " →")
        self.points = {}
        if data:
            xs, ys = zip(*data.values(), strict=True)

            xs, ys = (min(xs), max(xs)), (min(ys), max(ys))

            def pos(v, values, n):
                return 42 + (n - 84) * (
                    (v - min(values)) / (max(values) - min(values))
                    if max(values) > min(values)
                    else 0.5
                )

            for i in range(5):
                p.setPen(QPen(QColor("#e7efec"), 1))
                p.drawLine(30, int(42 + (h - 84) * i / 4), w - 30, int(42 + (h - 84) * i / 4))
                p.drawLine(int(42 + (w - 84) * i / 4), 30, int(42 + (w - 84) * i / 4), h - 30)
            for k in a.visible():
                u, v = data[k]
                pt = QPointF(pos(u, xs, w), h - pos(v, ys, h))
                self.points[k] = pt
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.setBrush(QColor("#09796c"))
                p.drawEllipse(pt, 7, 7)
            for k in sorted(a.selected()):
                pt = self.points[k]
                p.setPen(QPen(QColor("#a34b14"), 2))
                p.setBrush(QColor("#ffbc65"))
                p.drawEllipse(pt, 8, 8)
                p.drawText(pt + QPointF(-20, -13), a.names[k][:12])
        if self.path:
            p.setPen(QPen(QColor("#087864"), 2))
            p.drawPolyline(QPolygonF(self.path))
        p.end()

    def mousePressEvent(self, e):
        self.path = [e.position()]

    def mouseMoveEvent(self, e):
        if self.path:
            self.path.append(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        polygon = QPolygonF([*self.path, e.position()])
        self.path = []
        ids = [
            k
            for k, pt in self.points.items()
            if polygon.containsPoint(pt, Qt.OddEvenFill)
            or (pt - e.position()).manhattanLength() < 10
            and polygon.boundingRect().width() < 5
        ]
        self.owner.select(ids)
        self.update()


class Atlas(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.home = home
        self.store = museum.Museum(home.library)
        self.setWindowTitle("Studio · Life Atlas")
        self.setObjectName("base")
        self.resize(1160, 790)
        layout = dialog_body(self)
        head = line(layout)
        head.addWidget(label("Life Atlas", "title"))
        self.count = label("", "muted")
        head.addWidget(self.count)
        head.addStretch()
        self.example = button("Add eight examples", lambda: self.guard(self.examples))
        head.addWidget(self.example)
        self.saved = W.QComboBox()
        self.saved.setAccessibleName("Pinned studies")
        head.addWidget(self.saved)
        head.addWidget(button("Recall", lambda: self.guard(self.recall)))
        body = line(layout)
        left = W.QVBoxLayout()
        body.addLayout(left, 4)
        self.axes = W.QComboBox()
        self.axes.addItems(list(atlas.MAPS))
        left.addWidget(label("Projection", "tag"))
        left.addWidget(self.axes)
        self.query = W.QLineEdit()
        self.query.setPlaceholderText("Filter by name or ID")
        left.addWidget(self.query)
        self.table = W.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Card", *atlas.FEATURES])
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        left.addWidget(self.table)
        left.addWidget(
            label("Live cells at ticks 0–12. Activity counts cell changes per tick.", "muted", True)
        )
        self.map = Map(self)
        body.addWidget(self.map, 4)
        right = W.QVBoxLayout()
        body.addLayout(right, 3)
        right.addWidget(label("Exact neighbors", "tag"))
        self.distance_box = W.QComboBox()
        self.distance_box.addItems(atlas.METRICS)
        right.addWidget(self.distance_box)
        self.anchor = label("", "section")
        right.addWidget(self.anchor)
        self.near = W.QListWidget()
        self.near.setMinimumWidth(200)
        right.addWidget(self.near)
        right.addWidget(button("Open source card", lambda: self.guard(self.source)))
        layout.setStretchFactor(body, 2)
        layout.addWidget(
            label(
                "Draw a loop or select rows. Distances use all five standardized features. Map positions are exploratory.",
                "muted",
                True,
            )
        )
        clips = line(layout)
        self.views = []
        self.cache = {}
        for _ in range(3):
            col = W.QVBoxLayout()
            clips.addLayout(col, 1)
            title = label("", "section")
            v = Viewport()
            v.setMinimumSize(160, 110)
            col.addWidget(title)
            col.addWidget(v, 1)
            self.views.append((title, v))
        layout.setStretchFactor(clips, 1)
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setRange(0, 12)
        self.slider.setAccessibleName("Synchronized tick")
        layout.addWidget(self.slider)
        actions = line(layout)
        self.status = label("", "muted", True)
        actions.addWidget(self.status, 1)
        actions.addWidget(label("Control seed"))
        self.seed = W.QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setValue(10017)
        actions.addWidget(self.seed)
        self.pin = button("Pin", lambda: self.guard(self.save))
        actions.addWidget(self.pin)
        self.study = button("Study this region", lambda: self.guard(self.review), True)
        actions.addWidget(self.study)
        self.axes.currentIndexChanged.connect(lambda: self.map.update())
        self.distance_box.currentIndexChanged.connect(self.refresh)
        self.query.textChanged.connect(self.filter)
        self.table.itemSelectionChanged.connect(self.refresh)
        self.near.itemActivated.connect(lambda item: self.select([item.data(Qt.UserRole)]))
        self.slider.valueChanged.connect(self.seek)
        self.reload()
        self.load_pins()

    def guard(self, fn):
        try:
            fn()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def examples(self):
        atlas.examples(self.store)
        self.reload()

    def reload(self, fit=None):
        self.fit = fit or atlas.fit(self.store)
        self.names = {k: m["name"] for k, m in self.store.entries()}
        self.keys = sorted(self.fit["rows"], key=lambda k: (self.names[k], k))
        self.table.blockSignals(True)
        self.table.clearContents()
        self.table.setRowCount(len(self.keys))
        for row, k in enumerate(self.keys):
            for col, value in enumerate(
                [self.names[k], *[f"{v:.3g}" for v in self.fit["rows"][k]["raw"]]]
            ):
                item = W.QTableWidgetItem(value)
                item.setToolTip(k)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        self.query.clear()
        self.filter()
        self.select(self.keys[:1])

    def visible(self):
        return [k for i, k in enumerate(self.keys) if not self.table.isRowHidden(i)]

    def selected(self):
        return sorted(
            self.keys[x.row()]
            for x in self.table.selectionModel().selectedRows()
            if not self.table.isRowHidden(x.row())
        )

    def select(self, ids):
        self.table.blockSignals(True)
        self.table.clearSelection()
        for i, k in enumerate(self.keys):
            if k in ids:
                self.table.setRangeSelected(W.QTableWidgetSelectionRange(i, 0, i, 5), True)
        self.table.blockSignals(False)
        self.refresh()

    def filter(self):
        q = self.query.text().casefold()
        for i, k in enumerate(self.keys):
            self.table.setRowHidden(i, q not in (self.names[k] + " " + k).casefold())
        self.refresh()

    def refresh(self):
        self.guard(self.redraw)

    def redraw(self):
        ids = self.selected()
        self.count.setText(
            f"{len(self.visible())} of {len(self.keys)} shown · {len(self.fit['excluded'])} excluded"
        )
        self.status.setText(
            f"{len(ids)} selected · Controls sampled from all unselected compatible worlds"
            if self.keys
            else "Add examples or capture Life patterns in Museum"
        )
        self.study.setEnabled(bool(ids))
        self.pin.setEnabled(bool(ids))
        self.map.update()
        self.near.clear()
        self.anchor.setText("From " + self.names[ids[0]][:22] if ids else "Select a point")
        self.showing = ids[:3]
        if ids:
            for distance, k in atlas.neighbors(self.fit, ids[0], self.distance_box.currentText()):
                item = W.QListWidgetItem(f"{distance:.3f}    {self.names[k]}")
                item.setData(Qt.UserRole, k)
                item.setToolTip(k)
                self.near.addItem(item)
                if len(self.showing) < 3 and k not in ids:
                    self.showing.append(k)
        self.cache = {
            k: self.cache[k] if k in self.cache else atlas.clip(self.store.get(k))
            for k in self.showing
        }
        self.seek()

    def seek(self):
        for i, (title, v) in enumerate(self.views):
            if i < len(self.showing):
                k = self.showing[i]
                role = "Selected" if k in self.selected() else "Neighbor"
                title.setText(f"{role} · {self.names[k][:18]} · t {self.slider.value()}")
                v.display(self.cache[k][self.slider.value()])
            else:
                title.clear()
                v.display(None)

    def source(self):
        if self.selected():
            window = MuseumWindow(self, self.home.library)
            window.reload(self.selected()[0])
            window.exec()

    def freeze(self):
        return atlas.freeze(
            self.fit,
            self.selected(),
            self.axes.currentText(),
            self.distance_box.currentText(),
            self.seed.value(),
        )

    def load_pins(self, study=None):
        self.saved.clear()
        self.pins = atlas.pins(self.store, study)
        for key in self.pins:
            self.saved.addItem("Study " + key[:10], key)
        if study:
            self.saved.setCurrentIndex(self.saved.findData(atlas.digest(study)))

    def save(self):
        self.load_pins(self.freeze())
        self.status.setText("Pinned selection and matched random controls")

    def recall(self):
        if self.saved.currentData():
            study = self.pins[self.saved.currentData()]
            self.reload(study["fit"])
            self.axes.setCurrentText(study["projection"]["name"])
            self.distance_box.setCurrentText(study["metric"])
            self.seed.setValue(study["seed"])
            self.select([p["selected"] for p in study["pairs"]])
            atlas.require(self.freeze() == study, "Changed control assignment")

    def review(self):
        study = self.freeze()
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Experiment builder · Atlas")
        dialog.resize(750, 430)
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(label("Life boundary study", "title"))
        layout.addWidget(
            label(
                f"Uniform sampling without replacement · seed {study['seed']} · matched grid and source boundary. Each world runs 48 ticks on a torus and against fixed walls. Compare final live counts. Exploratory only.",
                "muted",
                True,
            )
        )
        table = W.QTableWidget(len(study["pairs"]), 2)
        table.setHorizontalHeaderLabels(["Selected", "Random control"])
        table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        for i, pair in enumerate(study["pairs"]):
            for j, arm in enumerate(["selected", "random"]):
                k = pair[arm]
                item = W.QTableWidgetItem(self.names[k] + " · " + k[:16])
                item.setToolTip(k)
                table.setItem(i, j, item)
        layout.addWidget(table)
        layout.addWidget(button("Create campaign", dialog.accept, True))
        if dialog.exec():
            root = self.home.destination("Create Atlas campaign")
            if root:
                self.load_pins(study)
                atlas.create(self.store, root, study)
                view = self.home.open(root)
                entry = next(r for r in self.home.library.recents() if r["id"] == view["id"])
                self.accept()
                self.home.action(entry, "Run queued tasks")
