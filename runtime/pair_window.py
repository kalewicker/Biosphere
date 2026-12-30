"""Two verified series on separate axes and optional paired logical-time differences."""

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer

from .analysis import Dataset
from .analysis_window import Series
from .desktop import dialog_body
from .frames import EXTENSIONS
from .plan import require
from .plots import difference, incompatibility, midranks
from .studio import ERRORS
from .studio_window import button, label, line


def load_attempt(library, entry, attempt):
    rows = library.streams(library.refresh(entry), only_attempt=attempt)
    require(rows and rows[0]["sealed"], "Choose a sealed worker")
    return Dataset(library, entry, rows[0])


class PairWindow(W.QDialog):
    def __init__(self, analysis):
        super().__init__(analysis)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.lab = analysis.parent()
        self.setWindowTitle("Analysis • Compare series")
        self.setObjectName("base")
        self.resize(970, 790)
        layout = dialog_body(self)
        header = line(layout)
        header.addWidget(label("Compare series", "title"))
        header.addStretch()
        self.attempt = W.QComboBox()
        self.attempt.setAccessibleName("Source attempt for B")
        current = self.lab.row["attempt"]
        self.attempt.addItem("B   /   Same attempt", current)
        for job in self.lab.library.refresh(self.lab.entry)["jobs"]:
            if job["profile"] in EXTENSIONS:
                for uid in job["attempts"]:
                    if uid != current:
                        self.attempt.addItem(f"B   /   {job['key']}   ·   {uid[:12]}", uid)
        header.addWidget(self.attempt)
        header.addWidget(button("Close", self.accept))
        self.boxes = []
        self.charts = []
        self.readouts = []
        self.source = analysis.dataset
        self.source_id = current
        self.notice = label("", "muted", True)
        layout.addWidget(self.notice)
        for i, name in enumerate(("A", "B", "B − A")):
            row = line(layout)
            title = label(name, "section")
            row.addWidget(title)
            if i == 2:
                self.delta_title = title
            if i < 2:
                box = W.QComboBox()
                box.setAccessibleName("Series " + name)
                self.boxes.append(box)
                row.addWidget(box, 1)
            readout = label("", "muted")
            self.readouts.append(readout)
            row.addWidget(readout)
            chart = Series()
            chart.setMinimumHeight(145)
            chart.color_offset = i
            chart.hatched = i == 2
            chart.brushed.connect(lambda start, end, lane, i=i: self.seek(i, end))
            self.charts.append(chart)
            layout.addWidget(chart, 1)
        active = analysis.chart.tracks[analysis.lane]
        self.fill(0, self.source, active)
        self.fill(1, self.source, next((t for t in analysis.chart.tracks if t is not active), None))
        if self.boxes[1].currentData() is active and self.boxes[1].count() > 1:
            self.boxes[1].setCurrentIndex(1)
        for box in self.boxes:
            box.currentIndexChanged.connect(self.draw)
        self.attempt.currentIndexChanged.connect(self.reload)
        self.draw()
        self.seek(0, analysis.chart.cursor)

    def fill(self, i, source, selected=None):
        box = self.boxes[i]
        box.blockSignals(True)
        box.clear()
        for name, tracks in source.observers.items():
            for track in tracks:
                box.addItem(f"{name}   /   {track.name}   ·   {track.row['worker'][:12]}", track)
                if track is selected:
                    box.setCurrentIndex(box.count() - 1)
        box.blockSignals(False)

    def reload(self):
        uid = self.attempt.currentData()
        if uid == self.source_id:
            self.fill(1, self.source)
            self.draw()
            return
        self.attempt.setEnabled(False)
        for chart in self.charts:
            chart.setEnabled(False)
        for box in self.boxes:
            box.setEnabled(False)
        self.notice.setText("Verifying B against recorded segments…")
        future = self.lab.pool.submit(load_attempt, self.lab.library, self.lab.entry, uid)
        timer = QTimer(self)

        def ready():
            if not future.done():
                return
            timer.stop()
            timer.deleteLater()
            self.attempt.setEnabled(True)
            for chart in self.charts:
                chart.setEnabled(True)
            for box in self.boxes:
                box.setEnabled(True)
            try:
                self.fill(1, future.result())
                self.draw()
            except ERRORS as exc:
                self.attempt.setCurrentIndex(0)
                self.notice.setText(f"Showing original attempt. Unable to verify B. {exc}")

        timer.timeout.connect(ready)
        timer.start(50)

    def draw(self):
        a, b = [box.currentData() for box in self.boxes]
        issue = incompatibility(a, b)
        self.aligned = all(a.definition[k] == b.definition[k] for k in ("phase", "clock"))
        domain = (
            (min(min(a.samples), min(b.samples)), max(max(a.samples), max(b.samples)))
            if self.aligned
            else None
        )
        tracks = [a, b]
        self.delta_title.setVisible(not issue)
        self.charts[2].setVisible(not issue)
        self.readouts[2].setVisible(not issue)
        if issue:
            self.notice.setText(
                f"{issue}. Separate axes only. Ranks are within each series, with ties averaged."
            )
        else:
            tracks.append(difference(a, b))
            self.notice.setText(
                "B minus A at identical post-commit times and seed. Hatching marks incomplete pairs. Click a chart to inspect a time."
            )
        self.ranks = []
        for chart, track in zip(self.charts, tracks):
            chart.load([track], domain)
            chart.first = chart.last = chart.cursor
            self.ranks.append(midranks(chart.data[0]) if issue else {})
        self.seek(0, self.charts[0].start)
        if not self.aligned:
            self.seek(1, self.charts[1].start)

    def seek(self, index, t):
        for i, ranks in enumerate(self.ranks):
            if not self.aligned and i != index:
                continue
            chart = self.charts[i]
            chart.first = chart.last = chart.cursor = t
            chart.update()
            v = chart.data[0].get(t)
            text = repr(v) if v is not None else "Missing"
            if t in ranks:
                text += f"   ·   rank {ranks[t]:.1f}%"
            self.readouts[i].setText(f"{chart.tracks[0].definition['clock']} {t}   /   {text}")
