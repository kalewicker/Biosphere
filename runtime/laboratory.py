"""Independent, read-only Studio viewer pinned to one worker attempt."""

import time
from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer

from .frames import EXTENSIONS, read_frame
from .plan import require
from .studio import ERRORS
from .studio_window import STYLE, button, label, line
from .viewport import Viewport

TITLES = {"life": "Life lattice", "field": "Gray–Scott field", "hypergraph": "Ordered hypergraph"}


def refresh(library, entry, previous):
    view = library.refresh(entry)
    rows = library.streams(view, only_attempt=previous["attempt"])
    row = next((r for r in rows if r["stream"] == previous["stream"]), None)
    require(row is not None, "Worker attempt unavailable")
    for tick, sha in previous["frames"].items():
        require(row["frames"].get(tick, sha) == sha, "Published frame changed")
    return row


class Laboratory(W.QMainWindow):
    def __init__(self, library, entry, row):
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.library = library
        self.entry = entry
        self.row = row
        self.pending = None
        self.loaded = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.next_refresh = time.monotonic() + 1
        self.ticks = []
        self.resize(1080, 780)
        self.setWindowTitle(f"Laboratory  /  {entry['name']}  /  {row['worker'][:10]}")
        base = W.QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        shell = W.QVBoxLayout(base)
        shell.setContentsMargins(0, 0, 0, 0)
        bar = W.QFrame()
        bar.setObjectName("bar")
        heading = W.QHBoxLayout(bar)
        heading.setContentsMargins(25, 16, 25, 16)
        heading.addWidget(label("Biosphere", "brand"))
        heading.addWidget(label("  LABORATORY", "tag"))
        heading.addStretch()
        self.state = label("", "tag")
        heading.addWidget(self.state)
        shell.addWidget(bar)
        body = W.QVBoxLayout()
        body.setContentsMargins(24, 12, 24, 18)
        body.setSpacing(12)
        shell.addLayout(body, 1)
        tools = line(body)
        kind = row["profile"]
        tools.addWidget(label(TITLES.get(kind, kind.title()), "title"))
        tools.addStretch()
        self.mode = W.QComboBox()
        self.mode.setAccessibleName("Display layer")
        self.mode.addItems(
            {
                "field": ["U concentration", "V concentration"],
                "hypergraph": ["Ordered incidence", "Directed • first → last"],
            }.get(kind, [])
        )
        self.mode.setVisible(bool(self.mode.count()))
        tools.addWidget(self.mode)
        self.canvas = Viewport()
        self.mode.currentIndexChanged.connect(self.canvas.change)
        if kind == "field":
            self.mode.setCurrentIndex(1)
        for text, fn in [
            ("−", lambda: self.canvas.magnify(0.8)),
            ("+", lambda: self.canvas.magnify(1.25)),
            ("Reset view", self.canvas.reset),
        ]:
            control = button(text, fn)
            control.setVisible(kind in EXTENSIONS)
            tools.addWidget(control)
        world = row["task"]
        if row["treatment"] is not None:
            world += f"   /   {row['treatment']}   ·   Seed {row['seed']}"
        identity = label(
            f"{entry['name']}   /   {world}   ·   Attempt {row['attempt'][:10]}   /   {row['worker'][:10]}",
            "muted",
            True,
        )
        identity.setToolTip(row["run"] + "\n" + row["worker"])
        body.addWidget(identity)
        body.addWidget(self.canvas, 1)
        self.metadata = label("", "muted", True)
        body.addWidget(self.metadata)
        self.info = label("", "section", True)
        self.canvas.inspected.connect(self.info.setText)
        body.addWidget(self.info)
        self.table = W.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Sample", "Tick", "Total", "Value"])
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.setVisible(kind not in EXTENSIONS)
        self.canvas.setVisible(kind in EXTENSIONS)
        body.addWidget(self.table, 1)
        controls = line(body)
        self.clock = label("", "section")
        controls.addWidget(self.clock)
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Recorded frame")
        controls.addWidget(self.slider, 1)
        self.follow = W.QCheckBox("Follow latest")
        self.follow.setChecked(not row["sealed"])
        controls.addWidget(self.follow)
        self.play = button("Play", self.toggle)
        controls.addWidget(self.play)
        self.follow.toggled.connect(self.follow_changed)
        self.slider.valueChanged.connect(self.seek)
        self.playback = QTimer(self)
        self.playback.timeout.connect(self.advance)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.setStyleSheet(STYLE)
        self.replace(row)
        self.timer.start(60)
        self.poll()

    def replace(self, row):
        old = self.target()
        self.row = row
        self.state.setText(
            "RECORDED   /   READ ONLY" if row["sealed"] else "LIVE PREVIEW   /   READ ONLY"
        )
        if row["profile"] not in EXTENSIONS:
            self.metadata.setText(
                f"No spatial view for {row['profile']}. Showing published progress samples."
            )
            self.table.setRowCount(len(row["points"]))
            for i, point in enumerate(row["points"]):
                for j, k in enumerate(("seq", "tick", "total", "value")):
                    self.table.setItem(i, j, W.QTableWidgetItem(str(point[k])))
            for control in (self.follow, self.slider, self.play):
                control.hide()
            return
        self.ticks = sorted(map(int, row["frames"]))
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, len(self.ticks) - 1))
        if self.ticks:
            self.slider.setValue(
                self.ticks.index(old)
                if old in self.ticks and not self.follow.isChecked()
                else len(self.ticks) - 1
            )
        self.slider.blockSignals(False)
        self.play.setEnabled(len(self.ticks) > 1)
        self.slider.setEnabled(len(self.ticks) > 1)
        if self.loaded in self.ticks:
            self.set_clock(self.loaded)
        if not self.ticks:
            self.loaded = None
            self.clock.clear()
            self.canvas.display(None)
            self.metadata.setText(
                "No retained frames" if row["sealed"] else "Waiting for a committed checkpoint…"
            )

    def target(self):
        return self.ticks[self.slider.value()] if self.ticks else None

    def seek(self):
        if not self.timer.isActive():
            self.timer.start(60)
        self.follow.setChecked(False)
        self.poll()

    def follow_changed(self, on):
        if on:
            self.stop()
            self.replace(self.row)

    def stop(self):
        self.playback.stop()
        self.play.setText("Play")

    def toggle(self):
        if self.playback.isActive():
            self.stop()
        else:
            self.follow.setChecked(False)
            if self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.play.setText("Pause")
            self.playback.start(450)

    def advance(self):
        if self.target() != self.loaded:
            return
        if self.slider.value() == self.slider.maximum():
            self.stop()
        else:
            self.slider.setValue(self.slider.value() + 1)

    def set_clock(self, tick):
        unit = {"life": "Tick", "field": "Step", "hypergraph": "Batch"}[self.row["profile"]]
        self.clock.setText(
            f"{unit} {tick}    ·    {self.ticks.index(tick) + 1} / {len(self.ticks)}"
        )

    def present(self, frame):
        self.canvas.display(frame)
        self.loaded = frame.tick
        self.set_clock(frame.tick)
        if frame.profile == "hypergraph":
            self.metadata.setText(
                f"{len(frame.edges)} of {frame.population} edges   ·   Circles are nodes   ·   Drag to rearrange the view"
            )
        else:
            boundary = "Periodic • faded seam copies" if frame.periodic else "Fixed zero"
            legend = (
                "Alive • teal"
                if frame.profile == "life"
                else "Display range 0 – 1   ·   Navy → yellow"
            )
            self.metadata.setText(
                f"{frame.width} × {frame.height}   ·   {boundary}   ·   {legend}   ·   Drag to pan"
            )
        self.statusBar().showMessage(f"Frame SHA-256   {self.row['frames'][str(frame.tick)]}")

    def poll(self):
        try:
            if self.pending:
                if not self.pending.done():
                    return
                job, self.pending = self.pending, None
                value = job.result()
                if isinstance(value, dict):
                    self.replace(value)
                    self.timer.setInterval(60)
                elif value.tick == self.target():
                    self.present(value)
            now = time.monotonic()
            tick = self.target()
            if tick is not None and self.loaded != tick:
                self.pending = self.pool.submit(read_frame, self.entry["path"], self.row, tick)
            elif not self.row["sealed"] and now >= self.next_refresh:
                self.next_refresh = now + 1
                self.pending = self.pool.submit(refresh, self.library, self.entry, self.row)
        except ERRORS as error:
            self.stop()
            self.loaded = None
            self.canvas.display(None)
            self.clock.clear()
            self.metadata.setText("Frame unavailable")
            self.statusBar().showMessage(str(error))
            if not self.row["sealed"]:
                # A rolling checkpoint can retire between discovery and read.
                self.next_refresh = time.monotonic()
                self.pending = self.pool.submit(refresh, self.library, self.entry, self.row)
                self.timer.start(1000)
            else:
                self.timer.stop()

    def closeEvent(self, event):
        self.stop()
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        event.accept()
