"""Studio scratch rig for the installed parallel-contact example."""

import json
from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtWidgets as W
from PySide6.QtCore import QIODevice, QPointF, QSaveFile, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from . import neuro
from .studio import ERRORS
from .studio_window import button, label, line, panel

INK = "#163739"
TEAL = "#06776b"
RUST = "#b34920"


class Recording(W.QWidget):
    def __init__(self, cursor):
        super().__init__()
        self.cursor = cursor
        self.setMinimumSize(510, 245)
        self.setCursor(Qt.CrossCursor)
        self.setAccessibleName(
            "Voltage and spike raster. Use the sample slider for exact values."
        )
        self.series = []

    def load(self, study, delivery):
        self.delivery = delivery
        self.series = [
            (study["original"]["frames"], study["original"]["emissions"], TEAL)
        ]
        if "fork" in study:
            self.series.append(
                (neuro.trace(study, "frames"), neuro.trace(study, "emissions"), RUST)
            )
        self.update()

    def mousePressEvent(self, event):
        fraction = (event.position().x() - 84) / (self.width() - 108)
        self.cursor.setValue(round(fraction * self.cursor.maximum()))

    mouseMoveEvent = mousePressEvent

    def paintEvent(self, _):
        if not self.series:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        width = self.width() - 108

        def x(t):
            return 84 + t / neuro.END * width

        h = self.height()
        low = min(-65, *(min(f["voltage_mV"]) for f in self.series[0][0]))
        for ms in range(0, 25, 4):
            col = round(x(ms * 1000))
            p.setPen(QColor("#dbe6e3"))
            p.drawLine(col, 5, col, h - 28)
            p.setPen(QColor(INK))
            p.drawText(col - 9, h - 7, str(ms))
        p.drawText(1, h - 7, "Time (ms)")
        for cell in (0, 1):
            top = 8 + cell * ((h - 95) // 2)
            height = (h - 95) // 2 - 17
            raster = h - 70 + 22 * cell
            p.setPen(QColor(INK))
            p.drawText(1, top + 14, f"Cell {cell}")
            p.drawText(1, raster + 4, f"Spike {cell}")
            p.drawText(1, top + height, f"{low:.0f} mV")
            p.setPen(QPen(QColor("#bed1ca"), 1, Qt.DotLine))
            p.drawLine(84, top, self.width() - 24, top)
            p.drawLine(84, raster, self.width() - 24, raster)
            for frames, events, color in self.series:
                edited = color == RUST
                p.setPen(
                    QPen(QColor(color), 2, Qt.DashLine if edited else Qt.SolidLine)
                )
                points = [
                    QPointF(
                        x(f["time_us"]),
                        top + height * (-50 - f["voltage_mV"][cell]) / (-50 - low),
                    )
                    for f in frames
                ]
                p.drawPolyline(QPolygonF(points))
                p.setPen(QPen(QColor(color), 3))
                for t in neuro.spikes(events, cell):
                    mark = round(x(t))
                    y = raster + (1 if edited else -9)
                    p.drawLine(mark, y, mark, y + 8)
        if self.delivery:
            arrival = round(x(self.delivery["arrival_us"]))
            p.setPen(QPen(QColor(RUST), 1, Qt.DashLine))
            p.drawLine(arrival, 5, arrival, h - 28)
            p.drawText(
                min(arrival + 4, self.width() - 55), 18, f"#{self.delivery['contact']}"
            )
        p.setPen(QPen(QColor(INK), 1))
        mark = round(x(self.cursor.value() * neuro.STEP))
        p.drawLine(mark, 3, mark, h - 28)
        p.end()


class NeuroLab(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.setObjectName("base")
        self.setWindowTitle("Biosphere Studio · NeuroLab")
        self.resize(990, 730)
        self.binary = home.library.binary
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.finish)
        self.study = None
        root = W.QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        head = line(root)
        head.addWidget(label("NeuroLab", "title"))
        head.addWidget(label("CURRENT CLAMP   /   TWO CELLS", "tag"))
        head.addStretch()
        self.export = button("Export recording…", self.save)
        head.addWidget(self.export)
        self.status = label("", "muted", True)
        root.addWidget(self.status)
        self.controls = W.QWidget()
        row = W.QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.controls)

        def choice(values, name):
            w = W.QComboBox()
            w.addItems(values)
            w.setAccessibleName(name)
            row.addWidget(w)
            w.currentIndexChanged.connect(self.invalidate)
            return w

        def number(name, low, high, value, step):
            row.addWidget(label(name), 0, Qt.AlignRight)
            w = W.QSpinBox()
            w.setRange(low, high)
            w.setSingleStep(step)
            w.setValue(value)
            w.setAccessibleName(name)
            row.addWidget(w)
            w.valueChanged.connect(self.invalidate)
            return w

        self.site = choice(["Cell 0", "Cell 1"], "Clamp site")
        self.current = number("Step pA", -1000, 2000, 400, 25)
        self.start = number("Start µs", 0, 23975, 1000, 25)
        self.duration = number("Duration µs", 25, 24000, 12000, 25)
        self.device = choice(["CPU · FP64", "Metal · FP32"], "Backend")
        self.run = button("Run step", self.sweep, True)
        row.addWidget(self.run)
        body = line(root)
        col = panel(body, 1)
        col.addWidget(label("Voltage & spike raster", "section"))
        col.addWidget(
            label(
                "Solid · original     – – suppressed     ·     Threshold −50 mV",
                "muted",
            )
        )
        self.cursor = W.QSlider(Qt.Horizontal)
        self.cursor.setRange(1, neuro.END // neuro.STEP)
        self.cursor.setAccessibleName("Sample time in 25 µs steps")
        self.cursor.valueChanged.connect(self.inspect)
        self.plot = Recording(self.cursor)
        col.addWidget(self.plot, 1)
        col.addWidget(self.cursor)
        self.state = label("", "", True)
        col.addWidget(self.state)
        side = panel(body)
        side.parentWidget().setFixedWidth(310)
        side.addWidget(label("Trace a connection", "section"))
        side.addWidget(label("Cell 0   →   Cell 1     /     2 contacts", "tag"))
        side.addWidget(
            label(
                "Select a delivery to inspect the circuit just before it takes effect.",
                "muted",
                True,
            )
        )
        self.events = W.QComboBox()
        self.events.setAccessibleName("Original contact and arrival time")
        self.events.currentIndexChanged.connect(self.select)
        side.addWidget(self.events)
        self.detail = label("", "", True)
        side.addWidget(self.detail)
        self.compare = button("Suppress && compare", self.branch, True)
        side.addWidget(self.compare)
        self.effect = label("", "", True)
        side.addWidget(self.effect)
        side.addStretch()
        self.spike = W.QComboBox()
        self.spike.setAccessibleName("Jump to recorded spike")
        self.spike.activated.connect(
            lambda i: self.cursor.setValue(self.spike.itemData(i) // neuro.STEP)
        )
        side.addWidget(label("Jump to spike", "tag"))
        side.addWidget(self.spike)
        for b in self.findChildren(W.QPushButton):
            b.setAutoDefault(False)
        self.sweep()

    def done(self, code):
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().done(code)

    def invalidate(self):
        self.study = None
        self.plot.series = []
        self.plot.update()
        self.events.clear()
        self.spike.clear()
        for widget in (self.compare, self.export, self.cursor, self.spike, self.events):
            widget.setEnabled(False)
        for item in (self.state, self.detail, self.effect):
            item.clear()
        self.status.setText("Draft · Run the step to record 24 ms at 25 µs intervals.")

    def submit(self, fn, *args):
        self.controls.setEnabled(False)
        self.events.setEnabled(False)
        self.compare.setEnabled(False)
        self.export.setEnabled(False)
        self.status.setText(
            "Recording…"
            if fn == neuro.sweep
            else "Replaying sham and suppression from the same checkpoint…"
        )
        self.job = self.pool.submit(fn, self.binary, *args)
        self.timer.start(30)

    def sweep(self):
        self.invalidate()
        self.submit(
            neuro.sweep,
            self.current.value(),
            self.start.value(),
            self.duration.value(),
            self.site.currentIndex(),
            bool(self.device.currentIndex()),
        )

    def branch(self):
        self.submit(neuro.fork, self.study, self.events.currentData())

    def finish(self):
        if not self.job.done():
            return
        self.timer.stop()
        self.controls.setEnabled(True)
        try:
            self.study = self.job.result()
        except ERRORS as exc:
            self.invalidate()
            self.status.setText(f"Recording failed · {str(exc)[:250]}")
            return
        original = self.study["original"]
        if "fork" not in self.study:
            self.events.blockSignals(True)
            for event in original["arrivals"]:
                self.events.addItem(
                    f"#{event['contact']}   ·   {event['arrival_us']:,} µs", event
                )
            self.events.blockSignals(False)
            self.select()
        else:
            self.display()
        self.events.setEnabled(bool(self.events.count()))
        self.compare.setEnabled(self.events.isEnabled())
        self.export.setEnabled(True)
        self.cursor.setEnabled(True)

    def select(self):
        if not self.study:
            return
        self.study.pop("fork", None)
        event = self.events.currentData()
        if event:
            link = next(
                c
                for c in self.study["request"]["contacts"]
                if c["id"] == event["contact"]
            )
            self.detail.setText(
                f"Fixed release   {link['amplitude'][0]:,} pA\nDelay   {link['delay_us']:,} µs\nSource spike   {event['arrival_us'] - link['delay_us']:,} µs"
            )
            self.cursor.setValue(event["arrival_us"] // neuro.STEP)
        self.display()

    def display(self):
        original = self.study["original"]
        branch = self.study.get("fork")
        frames = original["frames"]
        charge = sum(f["injected_fC"][self.site.currentIndex()] for f in frames)
        self.status.setText(
            f"Scratch run {original['checkpoint']['sha256'][:8]}   ·   {self.device.currentText()}   ·   25 µs/sample   ·   {charge:,.3f} fC clamp charge   ·   "
            + ("Sham matched original" if branch else "Original")
        )
        self.plot.load(self.study, self.events.currentData())
        self.spike.clear()
        for frames, events, color in self.plot.series:
            for e in events:
                arm = "Original" if color == TEAL else "Edited"
                self.spike.addItem(
                    f"{arm} · {e['cell']} · {e['emission_us']:,} µs", e["emission_us"]
                )
        self.spike.setEnabled(bool(self.spike.count()))
        self.spike.setCurrentIndex(-1)
        self.spike.setPlaceholderText(
            "Select a spike" if self.spike.count() else "No spikes"
        )
        if branch:
            before = neuro.spikes(original["emissions"], 1)
            after = neuro.spikes(neuro.trace(self.study, "emissions"), 1)

            def times(values):
                return ", ".join(f"{t:,}" for t in values) + " µs" if values else "none"

            if before == after:
                summary = "Same spike times"
            elif len(before) == len(after) == 1:
                summary = f"Spike shifted by {after[0] - before[0]:+,} µs"
            elif before and not after:
                summary = "No spike after suppression"
            else:
                summary = "Spike train changed"
            self.effect.setText(
                f"Cell 1 spikes\nSham   {times(before)}\nSuppressed   {times(after)}\n\n{summary}"
            )
            changed = sorted(set(before) ^ set(after))
            if changed:
                self.cursor.setValue(changed[0] // neuro.STEP)
        else:
            self.effect.setText(
                "Test one arrival against a sham replay."
                if self.events.count()
                else "No deliveries. Try 400 pA on cell 0 for 12,000 µs."
            )
        self.inspect()

    def inspect(self):
        if not self.study or not self.plot.series:
            return
        i = self.cursor.value() - 1
        rows = [f"{(i + 1) * neuro.STEP:,} µs    ·    Cell 0 / Cell 1"]
        for frames, _, color in self.plot.series:
            a, b = frames[i]["voltage_mV"]
            arm = "Original" if color == TEAL else "Suppressed"
            rows.append(f"{arm}    {a:.6f} / {b:.6f} mV")
        dose = self.plot.series[0][0][i]["injected_fC"][self.site.currentIndex()]
        rows.append(
            f"Step current over previous interval    {dose * 1000 / neuro.STEP:,.3f} pA"
        )
        self.state.setText("\n".join(rows))
        self.plot.update()

    def save(self):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Export recording", "neuro-clamp.json", "JSON (*.json)"
        )
        if path:
            out = QSaveFile(path)
            data = json.dumps(self.study, allow_nan=False).encode()
            if (
                not out.open(QIODevice.WriteOnly)
                or out.write(data) != len(data)
                or not out.commit()
            ):
                W.QMessageBox.warning(self, "Export failed", out.errorString())
