"""Compare archived field extractions and reproduce them on the CPU."""

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap

from . import field_context
from .desktop import dialog_body
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import palette


def raster(frame):
    # Shared V scale for the entire panel, including low-concentration tails.
    w, h = frame.width, frame.height
    pixels = bytes(
        round(255 * min(1, max(0, frame.pick(x, y)[2][1] / 0.02)))
        for y in range(h)
        for x in range(w)
    )
    image = QImage(pixels, w, h, w, QImage.Format_Indexed8).copy()
    image.setColorTable(palette("field"))
    return image


def picture(data):
    return QPixmap.fromImage(raster(field_context.frame(data, 0)))


class FieldView(W.QWidget):
    frame = None

    def display(self, frame, x, y):
        self.frame = frame
        self.center = (x, y)
        self.update()

    def paintEvent(self, event):
        if not self.frame:
            return
        image = raster(self.frame)
        target = image.size().scaled(self.size(), Qt.KeepAspectRatio)
        rect = self.rect()
        rect.setSize(target)
        rect.moveCenter(self.rect().center())
        painter = QPainter(self)
        painter.drawImage(rect, image)
        x, y = self.center
        w, h = rect.width() / image.width(), rect.height() / image.height()
        painter.setPen(QPen(QColor("#ff8245"), 3))
        painter.drawRect(round(rect.x() + x * w), round(rect.y() + y * h), round(w), round(h))
        painter.end()


class Comparison(W.QDialog):
    def __init__(self, parent, store, key):
        super().__init__(parent)
        self.store, self.key = store, key
        self.data = store.get(key)
        self.setWindowTitle("Gray–Scott · Context comparison")
        self.resize(970, 760)
        layout = dialog_body(self)
        head = line(layout)
        head.addWidget(label("Field context", "title"))
        head.addStretch()
        self.verify = button("Restore all on CPU", self.run, True)
        head.addWidget(self.verify)
        f = self.data["context"]["profile"]
        layout.addWidget(
            label(
                f"Center V ≥ {f['absolute_v']} at tick {f['assay']}   ·   Periodic grid   ·   Outside extract U = 1, V = 0   ·   Random seed {f['random_seed']}",
                "muted",
            )
        )
        self.table = W.QTableWidget(len(self.data["trials"]), 7)
        self.table.setHorizontalHeaderLabels(
            ["Region", "Halo", "Cells", "Intact V", "Isolated V", "First loss", "Outcome"]
        )
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(6, W.QHeaderView.ResizeToContents)
        self.table.setMinimumHeight(260)
        self.table.setMaximumHeight(290)
        layout.addWidget(self.table)
        assay = f["assay"] - f["capture"]
        for i, t in enumerate(self.data["trials"]):
            obs = t["observed"]
            loss = (
                "absent initially"
                if obs["initial"] == "absent"
                else str(obs["first_loss"] or "none")
            )
            for j, value in enumerate(
                [
                    t["selector"],
                    t["halo"],
                    len(t["sites"]),
                    f"{t['intact_v'][assay]:.6f}",
                    f"{t['observed_v'][assay]:.6f}",
                    loss,
                    t["outcome"],
                ]
            ):
                self.table.setItem(i, j, W.QTableWidgetItem(str(value)))
        self.table.resizeRowsToContents()
        panes = line(layout)
        self.views = []
        for title in ("Intact field · V", "Isolated region · V"):
            col = W.QVBoxLayout()
            panes.addLayout(col, 1)
            col.addWidget(label(title, "section"))
            v = FieldView()
            v.setAccessibleName(title)
            v.setMinimumHeight(140)
            col.addWidget(v, 1)
            self.views.append(v)
        layout.setStretchFactor(panes, 1)
        layout.addWidget(
            label(
                "V concentration    ·    Navy 0    →    Teal 0.01    →    Yellow ≥ 0.02    ·    Orange outline marks the sampled center",
                "muted",
            )
        )
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Field tick")
        self.slider.setRange(f["capture"], f["stop"])
        self.slider.setValue(f["assay"])
        layout.addWidget(self.slider)
        self.detail = label("", "section")
        layout.addWidget(self.detail)
        self.status = label(
            "Archived playback · Select a row to compare the same center across both fields.",
            "muted",
            True,
        )
        layout.addWidget(self.status)
        self.slider.valueChanged.connect(self.seek)
        self.table.currentCellChanged.connect(self.seek)
        self.table.selectRow(0)

    def seek(self):
        row = self.table.currentRow()
        if row < 0:
            return
        tick = self.slider.value()
        i = tick - self.data["origin"]["interval"][0]
        t = self.data["trials"][row]
        a = field_context.frame(self.data, i)
        b = field_context.frame(self.data, i, row)
        y, x = divmod(t["center"], a.width)
        self.views[0].display(a, x, y)
        self.views[1].display(b, x, y)
        self.detail.setText(
            f"Tick {tick}   ·   Center ({x}, {y})   ·   Intact {a.pick(x, y)[2][1]:.7f}   ·   Isolated {b.pick(x, y)[2][1]:.7f}"
        )

    def run(self):
        try:
            self.data = field_context.restore(self.store, self.key)
            self.seek()
            self.status.setText(
                "CPU restore verified · All intact and extracted frames match the archive."
            )
        except ERRORS as exc:
            self.status.setText(f"Restore rejected · {exc}")
