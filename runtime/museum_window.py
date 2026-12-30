"""Private Studio specimen browser and isolated transfer preview."""

import json
from datetime import datetime

from PySide6 import QtWidgets as W
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap

from . import museum
from .desktop import dialog_body
from .plan import require
from .studio import ERRORS
from .studio_window import STYLE, button, label, line
from .viewport import Viewport, palette


def snapshot(canvas):
    stream = QBuffer()
    stream.open(QIODevice.WriteOnly)
    require(canvas.grab().save(stream, "PNG"), "Could not capture viewport")
    return bytes(stream.data())


def picture(data):
    if data["kind"] == "field":
        from .field_context_window import picture as field_picture

        return field_picture(data)
    if data["kind"] == "organism":
        from .organism_window import picture as body_picture

        return body_picture(data)
    if data["kind"] == "photograph":
        pix = QPixmap()
        require(pix.loadFromData(bytes.fromhex(data["png"]), "PNG"), "Unreadable photograph")
        return pix
    frame = museum.source(data)
    cells = bytearray(frame.width * frame.height)
    for i in data["sites"]:
        cells[i] = 1
    image = QImage(
        bytes(cells), frame.width, frame.height, frame.width, QImage.Format_Indexed8
    ).copy()
    image.setColorTable(palette("life"))
    return QPixmap.fromImage(image)


class TargetWindow(W.QDialog):
    def __init__(self, parent, store, key):
        super().__init__(parent)
        self.store, self.key = store, key
        self.preview = None
        self.result_world = None
        self.setWindowTitle("Restore specimen")
        self.setObjectName("base")
        self.resize(940, 610)
        body = dialog_body(self)
        body.addWidget(label("Preview a new world", "title"))
        body.addWidget(
            label(
                "Choose a blank Life target. Confirmation opens a separate copy at the insertion tick.",
                "muted",
                True,
            )
        )
        tools = line(body)
        self.targets = W.QComboBox()
        self.targets.setAccessibleName("Destination world")
        self.targets.addItem("New matching empty world", "")
        for uid, name in store.store.entries():
            self.targets.addItem(f"{name}  ·  {uid[:8]}", uid)
        tools.addWidget(self.targets, 1)
        frame = museum.source(store.get(key))
        self.dx, self.dy = W.QSpinBox(), W.QSpinBox()
        for box, name, n in [(self.dx, "Shift X", frame.width), (self.dy, "Shift Y", frame.height)]:
            box.setPrefix(name + "  ")
            box.setAccessibleName(name)
            box.setRange(1 - n, n - 1)
            box.setEnabled(frame.periodic)
            box.valueChanged.connect(self.invalidate)
            tools.addWidget(box)
        self.targets.currentIndexChanged.connect(self.invalidate)
        self.check = button("Check target", self.validate)
        tools.addWidget(self.check)
        panes = line(body)
        self.views = []
        for title in ("Intact source", "Proposed insertion"):
            column = W.QVBoxLayout()
            panes.addLayout(column, 1)
            column.addWidget(label(title, "section"))
            view = Viewport()
            view.setAccessibleName(title)
            column.addWidget(view)
            self.views.append(view)
        body.setStretchFactor(panes, 1)
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setRange(0, 12)
        self.slider.setAccessibleName("Steps since insertion")
        self.slider.valueChanged.connect(self.seek)
        body.addWidget(self.slider)
        self.summary = label("", "muted", True)
        body.addWidget(self.summary)
        actions = line(body)
        self.status = label("", "section", True)
        actions.addWidget(self.status, 1)
        self.mapping = button("Cell mapping", self.show_mapping)
        actions.addWidget(self.mapping)
        actions.addWidget(button("Cancel", self.reject))
        self.commit = button("Confirm insertion", self.confirm, True)
        actions.addWidget(self.commit)
        self.validate()

    def invalidate(self):
        self.preview = None
        self.commit.setEnabled(False)
        self.mapping.setEnabled(False)
        self.slider.setEnabled(False)
        self.summary.clear()
        for v in self.views:
            v.display(None)
        self.status.setText("Check the target and mapping before inserting.")

    def validate(self):
        self.invalidate()
        try:
            p = self.preview = self.store.preview(
                self.key, self.targets.currentData(), self.dx.value(), self.dy.value()
            )
            self.slider.setValue(0)
            self.slider.setEnabled(True)
            self.seek()
            self.mapping.setEnabled(True)
            self.commit.setEnabled(True)
            matches = p.differences.count(0)
            self.summary.setText(
                f"{len(p.sites)} mapped cells   /   {matches} of 13 frames match after alignment   ·   B3/S23   ·   No external dependencies"
            )
        except ERRORS as exc:
            self.status.setText(str(exc))

    def seek(self):
        if self.preview:
            i = self.slider.value()
            a, b = self.preview.intact[i], self.preview.restored[i]
            self.views[0].display(a)
            self.views[1].display(b)
            self.status.setText(
                f"Source {a.tick}   /   Target {b.tick}   ·   {self.preview.differences[i]} differing cells"
            )

    def show_mapping(self):
        show_text(self, "Row-major source → target", self.preview.receipt())

    def confirm(self):
        if self.preview:
            try:
                self.result_world = self.store.confirm(self.preview)
                self.accept()
            except ERRORS as exc:
                self.invalidate()
                self.status.setText(str(exc))


def show_text(parent, title, data):
    dialog = W.QDialog(parent)
    dialog.setWindowTitle(title)
    box = W.QPlainTextEdit()
    box.setReadOnly(True)
    box.setPlainText(json.dumps(data, indent=2))
    W.QVBoxLayout(dialog).addWidget(box)
    dialog.resize(710, 520)
    dialog.exec()
    dialog.deleteLater()


class MuseumWindow(W.QDialog):
    def __init__(self, parent, library, visual=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(STYLE)
        self.setObjectName("base")
        self.setWindowTitle("Museum")
        self.resize(1040, 680)
        self.visual = visual
        self.library = library
        self.store = museum.Museum(library)
        self.key = None
        body = dialog_body(self)
        body.setContentsMargins(20, 16, 20, 18)
        head = line(body)
        head.addWidget(label("Museum", "title"))
        head.addWidget(label("LOCAL COLLECTION", "tag"))
        head.addStretch()
        self.new_specimen = button("New specimen", lambda: self.organism())
        head.addWidget(self.new_specimen)
        self.example = button("Add E10 glider", lambda: self.create("example"))
        head.addWidget(self.example)
        self.field = button("Add E10 field", lambda: self.create("field"))
        head.addWidget(self.field)
        if visual:
            self.photo = button("Save photograph", lambda: self.create("photo"))
            self.capture = button(
                "Capture pattern" if visual.tracked else "Capture live cells",
                lambda: self.create("life"),
                True,
            )
            head.addWidget(self.photo)
            head.addWidget(self.capture)
        else:
            body.addWidget(
                label("Open Visual Life to capture a moving pattern or a photograph.", "muted")
            )
        search = line(body)
        self.query = W.QLineEdit()
        self.query.setPlaceholderText("Filter name, origin, date, detector or ID")
        self.query.setAccessibleName("Search specimens")
        self.query.setClearButtonEnabled(True)
        search.addWidget(self.query, 1)
        self.kind = W.QComboBox()
        self.kind.setAccessibleName("Restorability")
        self.kind.addItems(
            ["All specimens", "Life · restorable", "Photographs", "Organisms", "Fields"]
        )
        search.addWidget(self.kind)
        self.grid = W.QCheckBox("Contact sheet")
        self.grid.setChecked(True)
        search.addWidget(self.grid)
        center = line(body)
        self.cards = W.QListWidget()
        self.cards.setAccessibleName("Specimen cards")
        self.cards.setResizeMode(W.QListView.Adjust)
        center.addWidget(self.cards, 5)
        panel = W.QVBoxLayout()
        center.addLayout(panel, 4)
        self.title = label("", "section", True)
        panel.addWidget(self.title)
        self.image = W.QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(300, 180)
        panel.addWidget(self.image, 1)
        self.details = label("", "muted", True)
        panel.addWidget(self.details)
        actions = line(panel)
        self.clone = button("Clone", lambda: self.create("clone"))
        self.info = button("Evidence", self.evidence)
        self.restore = button("Restore…", self.transfer, True)
        for control in (self.clone, self.info, self.restore):
            actions.addWidget(control)
        self.status = label("", "muted", True)
        body.addWidget(self.status)
        self.grid.toggled.connect(self.mode)
        self.cards.currentItemChanged.connect(self.select)
        self.query.textChanged.connect(self.filter)
        self.kind.currentIndexChanged.connect(self.filter)
        self.mode()
        self.reload()

    def mode(self):
        grid = self.grid.isChecked()
        self.cards.setViewMode(W.QListView.IconMode if grid else W.QListView.ListMode)
        self.cards.setMovement(W.QListView.Static)
        self.cards.setIconSize(QSize(145, 105) if grid else QSize(60, 44))
        self.cards.setGridSize(QSize(176, 182) if grid else QSize())
        self.cards.setWordWrap(True)
        self.cards.setSpacing(3)

    def reload(self, key=None):
        self.cards.clear()
        for uid, meta in self.store.entries():
            item = W.QListWidgetItem(meta["name"] + "\n" + meta["kind"].title())
            item.setData(Qt.UserRole, (uid, meta))
            item.setToolTip(uid)
            try:
                item.setIcon(
                    QIcon(picture(self.store.get(uid)).scaled(145, 105, Qt.KeepAspectRatio))
                )
            except ERRORS:
                item.setText(meta["name"] + " · unavailable")
            self.cards.addItem(item)
        self.filter()
        if key:
            for i in range(self.cards.count()):
                item = self.cards.item(i)
                if item.data(Qt.UserRole)[0] == key:
                    self.cards.setCurrentItem(item)

    def filter(self):
        first = None
        kind = (None, "life", "photograph", "organism", "field")[self.kind.currentIndex()]
        for i in range(self.cards.count()):
            item = self.cards.item(i)
            uid, meta = item.data(Qt.UserRole)
            date = datetime.fromtimestamp(meta["created_ns"] / 1e9).date()
            text = f"{uid} {date} {json.dumps(meta, ensure_ascii=False)}".casefold()
            match = (not kind or meta["kind"] == kind) and self.query.text().casefold() in text
            item.setHidden(not match)
            if match and first is None:
                first = item
        self.cards.setCurrentItem(first)
        self.select()

    def select(self):
        self.key = None
        self.status.clear()
        self.restore.setText("Restore…")
        self.title.setText("Choose a specimen")
        self.image.clear()
        self.details.clear()
        for btn in (self.clone, self.info, self.restore):
            btn.setEnabled(False)
        item = self.cards.currentItem()
        if not item or item.isHidden():
            return
        key, meta = item.data(Qt.UserRole)
        try:
            data = self.store.get(key)
            pix = picture(data)
            self.image.setPixmap(pix.scaled(350, 240, Qt.KeepAspectRatio))
            self.title.setText(meta["name"])
            self.status.setText("Specimen   ·   " + key[:12])
            date = datetime.fromtimestamp(meta["created_ns"] / 1e9).date()
            a, b = data["origin"]["interval"]
            parent = meta["parent"]
            interval = f"Tick {a}" if a == b else f"Ticks {a}–{b}"
            details = [
                f"{date}   /   {interval}   /   {meta['selector']}",
                data["origin"]["license"],
            ]
            if parent:
                details.append("Clone of " + parent[:12])
            if data["kind"] == "life":
                c = data["context"]
                boundary = "periodic" if c["periodic"] else "fixed wall"
                details.append(
                    f"Requires empty {c['width']} × {c['height']} {boundary} Life grid, B3/S23. Zero halo."
                )
                self.restore.setEnabled(True)
            elif data["kind"] == "field":
                details.append(
                    "Gray–Scott · Compare five halos around peak V and a matched random center. Playback is local. CPU restoration requires biosphere-field."
                )
                self.restore.setText("Compare halos…")
                self.restore.setEnabled(True)
            elif data["kind"] == "organism":
                details.append(
                    f"{len(data['stores'])} fixed particles · water sensor and release actuator"
                )
                self.restore.setText("Open editor…")
                self.restore.setEnabled(True)
            else:
                details.append("Photograph only. No simulation state was saved. Cannot resume.")
            events = list(self.store.history(key))
            details.append(
                f"{len(events)} transfer records   ·   {sum(e['status'] == 'rejected' for e in events)} rejected"
            )
            self.details.setText("\n\n".join(details))
            self.key = key
            self.clone.setEnabled(True)
            self.info.setEnabled(True)
        except ERRORS as exc:
            self.details.setText(str(exc))

    def create(self, kind):
        try:
            if kind == "example":
                name = "E10 · Glider"
                data = museum.e10()
            elif kind == "field":
                from .field_context import card

                name = "E10 · Gray–Scott field"
                data = card()
            else:
                name, ok = W.QInputDialog.getText(self, "New specimen", "Name")
                if not ok:
                    return
                if kind == "life":
                    data = museum.capture(self.visual.world, self.visual.tracked)
                elif kind == "photo":
                    data = museum.photograph(self.visual.world, snapshot(self.visual.canvas))
            key = (
                self.store.clone(self.key, name) if kind == "clone" else self.store.add(name, data)
            )
            self.query.clear()
            self.kind.setCurrentIndex(0)
            self.reload(key)
            self.status.setText("Saved locally   ·   " + key[:12])
        except ERRORS as exc:
            self.status.setText(str(exc))

    def evidence(self):
        try:
            data = self.store.get(self.key)
            show_text(
                self,
                "Source and transfers",
                {
                    "id": self.key,
                    "card": self.cards.currentItem().data(Qt.UserRole)[1],
                    "extract": {
                        k: v
                        for k, v in data.items()
                        if k not in ("world", "png", "intact", "playback")
                    },
                    "transfers": list(self.store.history(self.key)),
                },
            )
        except ERRORS as exc:
            self.status.setText(str(exc))

    def organism(self, key=None):
        from .organism_window import Editor

        dialog = Editor(self, self.store, key)
        dialog.exec()
        self.query.clear()
        self.kind.setCurrentIndex(0)
        self.reload(dialog.saved or key)
        dialog.deleteLater()

    def transfer(self):
        from .visual_window import VisualWindow

        try:
            kind = self.store.get(self.key)["kind"]
            if kind == "field":
                from .field_context_window import Comparison

                dialog = Comparison(self, self.store, self.key)
                dialog.exec()
                dialog.deleteLater()
                self.select()
                return
            if kind == "organism":
                self.organism(self.key)
                return
            dialog = TargetWindow(self, self.store, self.key)
            if dialog.exec():
                world = dialog.result_world
                window = VisualWindow(self.parent(), self.library, world.frame, world.source)
                window.setWindowTitle("Restored Life · " + self.title.text())
                window.show()
                self.accept()
            else:
                self.select()
            dialog.deleteLater()
        except ERRORS as exc:
            self.status.setText(str(exc))
