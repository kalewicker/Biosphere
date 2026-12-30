"""Independent Studio viewer pinned to one worker attempt."""

import time
from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer

from .desktop import WorkspaceLayout
from .frames import EXTENSIONS, read_frame
from .picking import mask_name
from .plan import require
from .studio import ERRORS
from .studio_window import STYLE, button, label, line
from .viewport import Viewport
from .worker_panel import WorkerPanel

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
            ("Inspect", self.inspect),
        ]:
            control = button(text, fn)
            control.setVisible(kind in EXTENSIONS)
            tools.addWidget(control)
        self.analysis = button("Analysis", self.show_analysis)
        self.analysis.setVisible(kind in EXTENSIONS)
        tools.addWidget(self.analysis)
        self.timeline = button("Timeline", self.show_timeline)
        self.timeline.setVisible(kind == "life")
        tools.addWidget(self.timeline)
        self.edit = button("Edit region", self.edit_region, True)
        self.edit.setVisible(kind == "life")
        self.edit.setEnabled(False)
        tools.addWidget(self.edit)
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
        self.worker = WorkerPanel(self)
        body.addWidget(self.worker)
        if kind in EXTENSIONS:
            self.canvas.picker = self.pool
            layers = line(body)
            self.mask = W.QCheckBox()

            def legend():
                self.mask.setText("Purple mask   /   " + mask_name(kind, self.canvas.mode))

            legend()
            self.mode.currentIndexChanged.connect(legend)
            self.mask.toggled.connect(self.canvas.show_mask)
            layers.addWidget(self.mask)
            layers.addStretch()
            layers.addWidget(label("Right-click to inspect layers", "muted"))
            self.depth = W.QComboBox()
            self.depth.setAccessibleName("Subjects under pointer, front to back")
            self.depth.setMinimumWidth(280)
            self.depth.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.depth.setPlaceholderText("No layer selected")
            self.depth.activated.connect(self.canvas.choose_layer)
            self.canvas.layers.connect(self.populate_depth)
            self.populate_depth(())
            layers.addWidget(self.depth)
        self.body = body
        body.addWidget(self.canvas, 1)
        self.metadata = label("", "muted", True)
        inspector = W.QWidget()
        details = W.QVBoxLayout(inspector)
        details.addWidget(self.metadata)
        self.info = label("", "section", True)
        self.canvas.inspected.connect(self.info.setText)
        details.addWidget(self.info)
        details.addStretch()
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
        self.play = button("Play recording", self.toggle)
        controls.addWidget(self.play)
        self.ms = W.QSpinBox()
        self.ms.setRange(1, 60000)
        self.ms.setValue(100)
        self.ms.setSuffix(" ms/unit")
        self.ms.setAccessibleName("Playback milliseconds per logical unit")
        self.ms.setVisible(kind in EXTENSIONS)
        controls.addWidget(self.ms)
        self.capture = button("Capture", self.export)
        self.capture.setVisible(kind in EXTENSIONS)
        tools.addWidget(self.capture)
        self.visual = button("Visual copy", self.visual_copy)
        self.visual.setVisible(kind == "life")
        controls.addWidget(self.visual)
        self.follow.toggled.connect(self.follow_changed)
        self.slider.valueChanged.connect(self.seek)
        self.slider.actionTriggered.connect(self.stop)
        self.playback = QTimer(self)
        self.playback.timeout.connect(self.advance)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.setStyleSheet(STYLE)
        self.workspace = WorkspaceLayout(self, "laboratory", inspector, "Inspection")
        if kind in EXTENSIONS:
            action = self.workspace.menu.menu().addAction("Observation mode")
            action.setObjectName("layout.observe")
            action.setShortcut("F11")
            self.addAction(action)
            action.triggered.connect(self.observe)
        self.replace(row)
        self.timer.start(60)
        self.poll()

    def observe(self):
        # Reuse the live canvas so selection, camera and attempt identity survive Esc.
        index = self.body.indexOf(self.canvas)
        if index < 0:
            return
        view = W.QDialog(self)
        view.setWindowTitle(self.windowTitle() + "  /  Esc to return")
        layout = W.QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

        def restore():
            self.body.insertWidget(index, self.canvas, 1)
            self.canvas.show()
            self.canvas.setFocus()
            view.deleteLater()

        view.finished.connect(restore)
        view.showMaximized()
        self.canvas.setFocus()

    def resizeEvent(self, event):
        # The scroll viewport may resize without changing the canvas dimensions.
        if hasattr(self, "canvas"):
            self.canvas.invalidate()
        super().resizeEvent(event)

    def populate_depth(self, hits):
        self.depth.clear()
        for hit in hits:
            self.depth.addItem(hit.label())
        self.depth.setEnabled(bool(hits))
        if hits:
            self.depth.setCurrentIndex(0)

    def export(self):
        from .capture import ExportDialog

        self.stop()
        try:
            ExportDialog(self).exec()
        except ERRORS as exc:
            self.statusBar().showMessage(str(exc))

    def visual_copy(self):
        from .visual_window import VisualWindow

        self.stop()
        try:
            tick = self.target()
            require(tick is not None and self.loaded == tick, "Choose a saved Life frame")
            frame = read_frame(self.entry["path"], self.row, tick)
            source = {k: self.row[k] for k in ("task", "run", "attempt", "worker")}
            source.update(project=self.entry["id"], tick=tick, sha256=self.row["frames"][str(tick)])
            VisualWindow(self, self.library, frame, source).show()
        except ERRORS as exc:
            self.statusBar().showMessage(str(exc))

    def show_analysis(self):
        from .analysis import Dataset
        from .analysis_window import Analysis

        self.stop()
        self.analysis.setEnabled(False)
        self.statusBar().showMessage("Verifying observations against recorded segments…")
        stream = self.row["stream"]
        future = self.pool.submit(Dataset, self.library, self.entry, self.row)
        check = QTimer(self)

        def ready():
            if not future.done():
                return
            check.stop()
            check.deleteLater()
            self.analysis.setEnabled(self.row["sealed"])
            self.statusBar().clearMessage()
            if self.row["stream"] != stream:
                return
            try:
                Analysis(self, future.result()).exec()
            except ERRORS as exc:
                self.statusBar().showMessage(str(exc))

        check.timeout.connect(ready)
        check.start(60)

    def show_timeline(self):
        from .timeline_window import TimelineWindow

        self.stop()
        try:
            TimelineWindow(self).exec()
        except ERRORS as exc:
            self.statusBar().showMessage(str(exc))

    def edit_region(self):
        from .region_window import Editor
        from .regions import checkpoint

        self.stop()
        frame = self.canvas.frame
        try:
            require(
                frame and self.loaded == frame.tick == self.target(), "Wait for a recorded frame"
            )
            project = self.library.project(self.entry)
            checkpoint(project, self.row, frame.tick)
            Editor(self, project, self.row, frame).exec()
        except ERRORS as exc:
            self.statusBar().showMessage(str(exc))

    def inspect(self):
        frame = self.canvas.frame
        if frame is None:
            self.statusBar().showMessage("Wait for a frame to inspect")
            return
        # Retain the displayed generation while a modal dialog runs its own event loop.
        title = f"Inspect {self.row['worker'][:10]}   ·   Boundary {frame.tick}"
        hint = (
            "Enter edge ID or node ID, e.g. edge 10"
            if frame.profile == "hypergraph"
            else "Cell x, y"
        )
        query, ok = W.QInputDialog.getText(self, title, hint)
        if ok:
            try:
                result = frame.inspect(query)
            except ValueError as error:
                W.QMessageBox.warning(self, title, str(error))
            else:
                W.QMessageBox.information(self, title, result)

    def replace(self, row):
        old = self.target()
        self.row = row
        self.capture.setEnabled(row["sealed"] and bool(row["frames"]))
        self.analysis.setEnabled(row["sealed"])
        self.timeline.setEnabled(row["sealed"])
        self.edit.setEnabled(row["sealed"])
        if row["sealed"] or not self.worker.view:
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
        if self.worker.preview_hash and self.follow.isChecked() and not row["sealed"]:
            return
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
        self.canvas.invalidate()
        if not self.timer.isActive():
            self.timer.start(60)
        self.follow.setChecked(False)
        self.poll()

    def follow_changed(self, on):
        self.worker.disable()
        if not on:
            self.worker.preview_hash = None
            self.loaded = None
        if on:
            self.stop()
            self.replace(self.row)

    def stop(self):
        self.playback.stop()
        self.ms.setEnabled(True)
        self.play.setText("Play recording")

    def toggle(self):
        if self.playback.isActive():
            self.stop()
        else:
            self.follow.setChecked(False)
            if self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.play.setText("Pause recording")
            self.ms.setEnabled(False)
            self.play_origin = self.target()
            self.play_started = time.monotonic_ns()
            self.playback.start(10)

    def advance(self):
        if self.target() != self.loaded:
            return
        if self.slider.value() == self.slider.maximum():
            self.stop()
        else:
            index = self.slider.value() + 1
            deadline = (
                self.play_started
                + (self.ticks[index] - self.play_origin) * self.ms.value() * 1000000
            )
            if time.monotonic_ns() >= deadline:
                self.slider.setValue(index)

    def set_clock(self, tick):
        unit = {"life": "Tick", "field": "Step", "hypergraph": "Batch"}[self.row["profile"]]
        index = self.ticks.index(tick)
        gap = tick - self.ticks[index - 1] - 1 if index else 0
        missing = f"   ·   gap of {gap}" if gap else ""
        self.clock.setText(f"{unit} {tick}    ·    {index + 1} / {len(self.ticks)}{missing}")

    def present(self, frame, live=None):
        self.canvas.display(frame, (self.entry["id"], self.row["stream"], self.row["worker"]))
        self.worker.preview_hash = live
        if live:
            self.loaded = None
            self.clock.setText(f"Live state   ·   {frame.tick}")
        else:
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
        checksum = live or self.row["frames"][str(frame.tick)]
        self.statusBar().showMessage(
            ("Live preview" if live else "Recorded frame") + f"   ·   SHA-256   {checksum}"
        )

    def poll(self):
        try:
            self.worker.update_status()
            if self.pending:
                if not self.pending.done():
                    return
                job, self.pending = self.pending, None
                value = job.result()
                if isinstance(value, dict):
                    self.replace(value)
                    self.timer.setInterval(60)
                elif isinstance(value, tuple):
                    view, frame = value
                    if (
                        frame
                        and self.worker.wants_frame()
                        and view["sha256"] == self.worker.view["sha256"]
                    ):
                        self.present(frame, view["sha256"])
                elif not self.worker.wants_frame() and value.tick == self.target():
                    self.present(value)
            now = time.monotonic()
            tick = self.target()
            if self.worker.wants_frame():
                self.worker.fetch(now)
                if self.pending:
                    return
            elif tick is not None and self.loaded != tick:
                self.pending = self.pool.submit(read_frame, self.entry["path"], self.row, tick)
            if not self.pending and not self.row["sealed"] and now >= self.next_refresh:
                self.next_refresh = now + 1
                self.pending = self.pool.submit(refresh, self.library, self.entry, self.row)
        except ERRORS as error:
            self.worker.disable()
            self.worker.preview_hash = None
            self.state.setText("UNKNOWN")
            self.pending = None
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
        self.canvas.invalidate()
        self.stop()
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        event.accept()
