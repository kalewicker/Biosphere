"""Linked native series, raw contributions and world inspection."""

import json
from bisect import bisect_left
from collections import Counter
from html import escape
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import (
    QAbstractTableModel,
    QBuffer,
    QIODevice,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap

from .analysis import Dataset, Interval
from .desktop import dialog_body
from .plan import require
from .plots import envelope, values
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import Viewport

COLORS = ("#007c70", "#cb6328", "#6154bd", "#a34667", "#31639c", "#6a7524")


class Series(W.QWidget):
    brushed = Signal(int, int, int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(340, 230)
        self.setAccessibleName("Time series. Drag to select or use the interval fields.")
        self.anchor = None

        self.setMouseTracking(True)
        self.hatched = False
        self.color_offset = 0

    def load(self, tracks, domain=None):
        require(
            tracks and all(t.definition == tracks[0].definition for t in tracks),
            "Use separate axes for unlike measures",
        )
        self.anchor = None
        self.tracks = tracks
        self.data = [values(t) for t in tracks]
        self.start, self.end = domain or (
            min(min(d) for d in self.data),
            max(max(d) for d in self.data),
        )
        self.first, self.last = self.start, self.end
        self.cursor = self.start
        self.cache = None
        self.setToolTip("")
        numeric = [v for d in self.data for v in d.values() if v is not None]
        self.low = min(numeric, default=0)
        self.high = max(numeric, default=1)
        if self.low == self.high:
            pad = max(0.5, abs(self.low) * 0.01)
            self.low -= pad
            self.high += pad
        self.update()

    def reduced(self):
        width = max(1, round((self.width() - 92) * self.devicePixelRatioF()))
        if self.cache != width:
            self.runs = []
            self.gaps = []
            self.hits = {}
            for data, track in zip(self.data, self.tracks, strict=True):
                stride = track.definition["stride"]
                runs = envelope(data.items(), self.start, self.end, width, stride)
                self.runs.append(runs)
                gaps = []
                left = self.start
                for run in runs:
                    for t, v in run:
                        self.hits.setdefault(round(self.x(t)), []).append((t, v))
                    if left < run[0][0]:
                        gaps.append((left, run[0][0] - stride))
                    left = run[-1][0] + stride
                if left <= self.end:
                    gaps.append((left, self.end))
                self.gaps.append(gaps)
            self.cache = width
        return self.runs

    def probe(self, pos):
        # Prefer visible extrema near the pointer. Always return original values.
        t = self.time_at(pos)
        self.reduced()
        x = round(pos.x())
        nearby = (
            (abs(self.y(v) - pos.y()), abs(self.x(k) - pos.x()), k)
            for pixel in range(x - 2, x + 3)
            for k, v in self.hits.get(pixel, ())
            if abs(self.x(k) - pos.x()) <= 1.5 and abs(self.y(v) - pos.y()) <= 5
        )
        return min(nearby, default=(0, 0, t))[2]

    def readout(self, t):
        lines = [f"{self.tracks[0].definition['clock']} {t}"]
        for track, data in zip(self.tracks, self.data, strict=True):
            sample = track.samples.get(t, {})
            text = (
                repr(data[t])
                if data.get(t) is not None
                else sample.get("reason") or "No valid sample"
            )
            lines.append(f"{track.name}   ·   {text} {track.definition['units']}")
        return "\n".join(lines)

    def x(self, tick):
        return 66 + (self.width() - 92) * (tick - self.start) / max(1, self.end - self.start)

    def y(self, value):
        return 38 + (self.height() - 83) * (self.high - value) / (self.high - self.low)

    def time_at(self, pos):
        return max(
            self.start,
            min(
                self.end,
                round(self.start + (pos.x() - 66) * (self.end - self.start) / (self.width() - 92)),
            ),
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = self.probe(event.position())
            self.edge = self.anchor
            self.update()

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.edge = self.probe(event.position())
            self.update()
        else:
            self.setToolTip(self.readout(self.probe(event.position())))

    def mouseReleaseEvent(self, event):
        if self.anchor is None:
            return
        pos = event.position()
        end = self.probe(pos)
        first, self.anchor = self.anchor, None

        def distance(i):
            value = self.data[i].get(end)
            return abs(pos.y() - (self.y(value) if value is not None else self.height() - 33))

        self.brushed.emit(first, end, min(range(len(self.tracks)), key=distance))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        x, y = self.x, self.y
        first, last = (
            (self.first, self.last) if self.anchor is None else sorted((self.anchor, self.edge))
        )
        p.fillRect(
            QRectF(x(first) - 4, 29, x(last) - x(first) + 8, self.height() - 54), QColor("#dcefe9")
        )
        p.setPen(QColor("#315450"))
        d = self.tracks[0].definition
        p.drawText(12, 19, f"{d['observer']}   ·   {d['units']}")
        p.drawText(self.width() // 2 - 20, self.height() - 6, d["clock"])
        for i in range(5):
            v = self.low + i * (self.high - self.low) / 4
            p.setPen(QColor("#d5e0df"))
            p.drawLine(QPointF(66, y(v)), QPointF(self.width() - 26, y(v)))
            p.setPen(QColor("#456662"))
            p.drawText(QRectF(0, y(v) - 10, 61, 20), Qt.AlignRight | Qt.AlignVCenter, f"{v:.4g}")
        for t in sorted({round(self.start + i * (self.end - self.start) / 4) for i in range(5)}):
            p.drawText(QRectF(x(t) - 27, self.height() - 29, 54, 20), Qt.AlignCenter, str(t))
        for i, runs in enumerate(self.reduced()):
            color = QColor(COLORS[(i + self.color_offset) % len(COLORS)])
            p.setPen(QPen(color, 2, Qt.DashLine if i % 2 else Qt.SolidLine))
            p.setBrush(color)
            for left, right in self.gaps[i]:
                if self.hatched:
                    a = max(66, x(left - 0.5))
                    b = min(self.width() - 26, x(right + 0.5))
                    p.fillRect(
                        QRectF(a, 32, max(1, b - a), self.height() - 70),
                        QBrush(QColor("#92694f"), Qt.BDiagPattern),
                    )
                p.drawText(QPointF(x(left) - 4, self.height() - 30), "×")
            for run in runs:
                prev = None
                for t, value in run:
                    point = QPointF(x(t), y(value))
                    if prev is not None:
                        p.drawLine(prev, point)
                    if len(self.data[i]) < 150 or len(run) == 1:
                        p.drawEllipse(point, 2.5, 2.5)
                    prev = point
            value = self.data[i].get(self.cursor)
            if value is not None:
                p.drawEllipse(QPointF(x(self.cursor), y(value)), 2.5, 2.5)
        p.setPen(QPen(QColor("#153b37"), 1, Qt.DotLine))
        p.drawLine(QPointF(x(self.cursor), 26), QPointF(x(self.cursor), self.height() - 27))
        p.end()

    def image(self, interval):
        chart = Series()
        from dataclasses import replace

        tracks = [
            replace(
                t,
                samples={
                    k: s for k, s in t.samples.items() if interval.first <= k <= interval.last
                },
            )
            for t in interval.tracks
        ]
        tracks = [t for t in tracks if t.samples]
        chart.resize(1000, 360)
        chart.load(tracks, (interval.first, interval.last))
        chart.cursor = self.cursor
        chart.first = interval.first
        chart.last = interval.last
        pix = QPixmap(1000, 370 + len(tracks) * 22)
        pix.fill(Qt.white)
        painter = QPainter(pix)
        painter.drawPixmap(0, 0, chart.grab())
        for i, t in enumerate(tracks):
            painter.setPen(QColor(COLORS[i % len(COLORS)]))
            painter.drawText(20, 377 + i * 22, t.name + "   /   " + t.row["worker"][:12])
        painter.end()
        stream = QBuffer()
        stream.open(QIODevice.WriteOnly)
        if not pix.save(stream, "PNG"):
            raise ValueError("Unable to render chart")
        return bytes(stream.data())


class Samples(QAbstractTableModel):
    fields = (
        "start",
        "treatment",
        "seed",
        "value",
        "units",
        "status",
        "reason",
        "inherited",
        "right_censored",
        "selected",
        "attempt_id",
    )

    def __init__(self, parent):
        super().__init__(parent)
        self.interval = None

    def rowCount(self, parent):
        return len(self.interval.rows) if self.interval and not parent.isValid() else 0

    def columnCount(self, parent):
        return 0 if parent.isValid() else len(self.fields)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return (
                self.interval.definition["clock"].title()
                if section == 0 and self.interval
                else self.fields[section].replace("_", " ").title()
            )

    def data(self, index, role):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ForegroundRole, Qt.ToolTipRole):
            return None
        t, i = self.interval.rows[index.row()]
        if role == Qt.ForegroundRole:
            return QColor(COLORS[i % len(COLORS)])
        value = self.interval.tracks[i].record(t)[self.fields[index.column()]]
        return str(value) if value is not None else "—"


class Analysis(W.QDialog):
    def __init__(self, lab, dataset=None):
        super().__init__(lab)
        self.dataset = dataset or Dataset(lab.library, lab.entry, lab.row)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Analysis")
        self.setObjectName("base")
        self.resize(1120, 770)
        shell = dialog_body(self)
        top = line(shell)
        top.addWidget(label("Analysis", "title"))
        top.addWidget(label(lab.row["task"] + "   /   " + lab.row["attempt"][:10], "muted"))
        top.addStretch()
        self.paired = button("Compare series", self.compare_series)
        top.addWidget(self.paired)
        top.addWidget(button("Distribution", self.distribution))
        top.addWidget(button("Evidence", self.evidence))
        from .notebook_window import annotate

        self.note = button("Add note", lambda: annotate(self, lab.library))
        top.addWidget(self.note)
        top.addWidget(button("Export CSV", lambda: self.save(False)))
        top.addWidget(button("Save chart + data", lambda: self.save(True), True))
        query = line(shell)
        self.measure = W.QComboBox()
        self.measure.setAccessibleName("Measure")
        self.measure.addItems(list(self.dataset.observers))
        query.addWidget(self.measure)
        self.cohort = W.QComboBox()
        self.cohort.setAccessibleName("Cohort")
        query.addWidget(self.cohort, 1)
        self.first, self.last = W.QSpinBox(), W.QSpinBox()
        for box, name in [(self.first, "From"), (self.last, "Through")]:
            query.addWidget(label(name))
            box.setAccessibleName(name)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(self.bounds)
            query.addWidget(box)
        query.addWidget(button("Full range", self.reset))
        split = W.QSplitter(Qt.Vertical)
        shell.addWidget(split, 1)
        upper = W.QWidget()
        split.addWidget(upper)
        layout = W.QVBoxLayout(upper)
        layout.setContentsMargins(0, 0, 0, 0)
        tiles = line(layout)
        plot = W.QVBoxLayout()
        tiles.addLayout(plot, 3)
        self.chart = Series()
        self.chart.brushed.connect(self.select)
        plot.addWidget(self.chart, 1)
        self.legend = label("", "muted", True)
        self.legend.setTextFormat(Qt.RichText)
        plot.addWidget(self.legend)
        world = W.QVBoxLayout()
        tiles.addLayout(world, 2)
        self.view = Viewport()
        self.view.setMinimumSize(250, 210)
        world.addWidget(self.view, 1)
        self.frame_status = label("", "muted", True)
        world.addWidget(self.frame_status)
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("World clock within selection")
        self.slider.valueChanged.connect(self.seek)
        world.addWidget(self.slider)
        self.summary = label("", "section", True)
        layout.addWidget(self.summary)
        self.details = label("", "muted", True)
        layout.addWidget(self.details)
        self.table = W.QTableView()
        self.table.setAccessibleName("Samples in selection")
        self.samples = Samples(self.table)
        self.table.setModel(self.samples)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.selectionModel().currentRowChanged.connect(self.inspect)
        self.table.setColumnWidth(0, 64)
        self.table.setColumnWidth(2, 55)
        self.table.setColumnWidth(3, 165)
        self.table.setColumnWidth(4, 125)
        self.table.setColumnWidth(6, 140)
        self.table.setColumnWidth(8, 130)
        split.addWidget(self.table)
        split.setSizes([420, 240])
        self.notice = label(
            "Drag across the plot to select an interval. Select a row to inspect its world.",
            "muted",
            True,
        )
        shell.addWidget(self.notice)
        self.measure.currentIndexChanged.connect(self.populate)
        self.cohort.currentIndexChanged.connect(self.reset)
        self.populate()

    def compare_series(self):
        from .pair_window import PairWindow

        try:
            PairWindow(self).exec()
        except ERRORS as exc:
            self.notice.setText(str(exc))

    def populate(self):
        tracks = self.dataset.observers[self.measure.currentText()]
        old = self.cohort.currentIndex()
        self.cohort.blockSignals(True)
        self.cohort.clear()
        self.cohort.addItem("All started attempts", tracks)
        selected = [t for t in tracks if t.worker["selected"]]
        self.cohort.addItem("Selected by campaign", selected)
        self.cohort.model().item(1).setEnabled(bool(selected))
        for t in tracks:
            self.cohort.addItem(t.name, [t])
        self.cohort.setCurrentIndex(max(0, old))
        self.cohort.blockSignals(False)
        self.view.change(int(self.measure.currentText() == "center_v"))
        self.reset()

    def reset(self):
        self.chart.load(self.cohort.currentData())
        for box in (self.first, self.last):
            box.blockSignals(True)
            box.setRange(self.chart.start, self.chart.end)
            box.blockSignals(False)
        self.select(self.chart.start, self.chart.end, 0)

    def bounds(self):
        first, last = self.first.value(), self.last.value()
        if first > last:
            first = last = first if self.sender() == self.first else last
        self.select(first, last, 0)

    def select(self, first, last, lane):
        chart = self.chart
        interval = self.interval = Interval(chart.tracks, first, last)
        chart.first, chart.last = interval.first, interval.last
        for box, t in [(self.first, interval.first), (self.last, interval.last)]:
            box.blockSignals(True)
            box.setValue(t)
            box.blockSignals(False)
        self.slider.blockSignals(True)
        self.slider.setRange(interval.first, interval.last)
        self.slider.blockSignals(False)
        self.samples.beginResetModel()
        self.samples.interval = interval
        self.samples.endResetModel()
        d = interval.definition
        missing = sum(chart.tracks[i].samples[t]["status"] == "missing" for t, i in interval.rows)
        self.summary.setText(
            f"{d['clock'].title()} {interval.first}–{interval.last}   /   {len(interval.rows)} samples   ·   {missing} missing   ·   {len({i for _, i in interval.rows})} worker attempts   ·   {self.dataset.provenance['planned_runs']} planned runs"
        )
        self.details.setText(
            f"{d['observer']}   ·   {d['units']}   ·   {d['estimator']}   ·   {d['phase']}   ·   {d['missing_policy']}   /   × missing   ·   No pooling or uncertainty estimates"
        )
        self.legend.setText(
            " &nbsp; ".join(
                f'<span style="color:{COLORS[i]}">{"┄" if i % 2 else "━"} {escape(t.name)}</span>'
                for i, t in enumerate(chart.tracks[:4])
            )
            + ("   …" if len(chart.tracks) > 4 else "")
        )
        self.lane = lane
        self.seek(last)

    def seek(self, tick):
        rows = self.interval.rows
        idx = bisect_left(rows, (tick, self.lane))
        if idx >= len(rows) or rows[idx] != (tick, self.lane):
            idx = bisect_left(rows, (tick,))
        self.table.setCurrentIndex(self.samples.index(idx, 0))

    def inspect(self, index, *_):
        if not index.isValid():
            return
        t, i = self.interval.rows[index.row()]
        self.lane = i
        self.chart.cursor = t
        self.chart.update()
        self.slider.blockSignals(True)
        self.slider.setValue(t)
        self.slider.blockSignals(False)
        track = self.chart.tracks[i]
        sample = track.samples[t]
        self.view.display(None)
        try:
            frame = self.dataset.world(track, t)
            self.view.display(frame)
            detail = "Saved world" if frame else "No saved world"
            if sample["status"] == "missing":
                detail = "Missing · " + str(sample["reason"])
            elif sample["inherited"]:
                detail += " · inherited observation"
        except ERRORS as exc:
            detail = str(exc)
        self.frame_status.setText(
            f"{track.name}   /   {track.definition['clock']} {t}   /   {detail}"
        )

    def show_text(self, title, text):
        dialog = W.QDialog(self)
        dialog.setWindowTitle(title)
        layout = W.QVBoxLayout(dialog)
        box = W.QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(text)
        layout.addWidget(box)
        dialog.resize(720, 480)
        dialog.exec()
        dialog.deleteLater()

    def evidence(self):
        track = self.chart.tracks[self.lane]
        self.show_text(
            "Sample evidence", json.dumps(self.dataset.evidence(track, self.chart.cursor), indent=2)
        )

    def distribution(self):
        lines = []
        for i, track in enumerate(self.chart.tracks):
            values = Counter(track.samples[t]["value"] for t, j in self.interval.rows if i == j)
            lines.append(
                f"{track.name}   /   {track.definition['units']}   /   {values.pop(None, 0)} missing"
            )
            lines.extend(f"{value}    ×    {values[value]}" for value in sorted(values))
        self.show_text("Observed frequencies by worker", "\n".join(lines))

    def save(self, image):
        suffix = "zip" if image else "csv"
        name, _ = W.QFileDialog.getSaveFileName(
            self, "Export selected interval", "analysis." + suffix, f"{suffix.upper()} (*.{suffix})"
        )
        if name:
            try:
                self.interval.export(
                    Path(name),
                    self.dataset.provenance,
                    self.chart.image(self.interval) if image else None,
                )
                self.notice.setText("Saved " + name)
            except ERRORS as exc:
                self.notice.setText(str(exc))
