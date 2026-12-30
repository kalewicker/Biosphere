"""Guided W01 study using the same plots and spatial inspection as Studio."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QTimer

from .analysis_window import Series
from .desktop import dialog_body
from .studio import ERRORS
from .studio_window import button, label, line
from .tutorial import MODEL, Guide, coordinates
from .viewport import Viewport


class Tutorial(W.QDialog):
    def __init__(self, home, entry):
        super().__init__(home)
        self.guide = Guide(home.library, entry)
        self.setObjectName("base")
        self.setWindowTitle("Studio • The edge of the world")
        self.resize(960, 650)
        self.shell = dialog_body(self)
        self.shell.setContentsMargins(22, 20, 22, 20)
        self.heading = label("", "tag")
        self.shell.addWidget(self.heading)
        self.title = label("", "title")
        self.shell.addWidget(self.title)
        self.body = None
        self.pending = None
        self.note = label("", "muted", True)
        self.shell.addWidget(self.note)
        row = line(self.shell)
        row.addWidget(button("Close", self.reject))
        row.addStretch()
        self.back = button("Back", lambda: self.page(self.index - 1))
        row.addWidget(self.back)
        self.next = button("", self.advance, True)
        self.next.setDefault(True)
        row.addWidget(self.next)
        self.page(self.guide.stage)

    def reject(self):
        if not self.pending:
            super().reject()

    def work(self, fn, target):
        self.setEnabled(False)
        self.note.setText("Checking project evidence…")
        pool = ThreadPoolExecutor(max_workers=1)
        self.pending = pool.submit(fn)
        pool.shutdown(wait=False)

        def poll():
            if not self.pending.done():
                QTimer.singleShot(40, poll)
                return
            done, self.pending = self.pending, None
            self.setEnabled(True)
            try:
                done.result()
                self.page(target)
            except ERRORS as exc:
                self.note.setText(str(exc))

        QTimer.singleShot(40, poll)

    def advance(self):
        g = self.guide
        i = self.index
        if i == 0 and not g.stage:

            def run():
                g.run(MODEL)
                g.observe()

            self.work(run, 1)
        elif i == 3 and g.stage < 4:
            cell = self.cells.currentData()
            self.work(lambda: g.fork(cell), 4)
        elif i == 4 and g.stage < 5:
            self.work(g.preserve, 5)
        elif i == 5 and g.stage < 6:
            self.work(g.restore, 6)
        elif i == 6:
            path, _ = W.QFileDialog.getSaveFileName(
                self, "Export linked report", "W01.html", "HTML (*.html)"
            )
            if path:
                try:
                    Path(path).write_text(g.report(), encoding="utf-8")
                    self.note.setText(
                        f"Saved {path}  ·  Reopen from Project actions → Guided tutorial."
                    )
                except ERRORS as exc:
                    self.note.setText(str(exc))
        else:
            self.page(i + 1)

    def page(self, i):
        self.index = i
        if self.body:
            self.shell.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = W.QWidget()
        self.shell.insertWidget(2, self.body, 1)
        self.col = W.QVBoxLayout(self.body)
        self.col.setContentsMargins(0, 8, 0, 8)
        self.back.setEnabled(i > 0)
        self.next.setEnabled(True)
        self.note.clear()
        self.heading.setText(f"W01    /    THE EDGE OF THE WORLD     •     {i + 1} OF 7")
        self.title.setText(
            [
                "Read the effective recipe",
                "Check five live cells",
                "Analysis  /  Linked timeline",
                "Choose an edit at checkpoint 24",
                "Compare three continuations",
                "Preview the Museum transfer",
                "Reopen the evidence",
            ][i]
        )
        self.next.setText(
            "Continue"
            if i < self.guide.stage
            else [
                "Run both arms",
                "Link counts",
                "Select torus at 24",
                "Run three branches",
                "Save original glider",
                "Restore and verify",
                "Export report",
            ][i]
        )
        [
            self.recipe,
            self.fixture,
            self.analysis,
            self.choose,
            self.compare,
            self.preview,
            self.links,
        ][i]()
        # Re-enabling after an asynchronous step can leave the dialog without focus.
        if i == 3 and self.cells.isEnabled():
            self.cells.setFocus()
        elif i in (1, 4):
            self.views[0].setFocus()
        elif i == 2:
            self.slider.setFocus()
        else:
            self.next.setFocus()

    def panes(self, names):
        compact = len(names) > 1 and self.width() < 390 * len(names)
        if compact:
            tabs = W.QTabWidget()
            tabs.setAccessibleName("Recorded worlds")
            self.col.addWidget(tabs, 1)
        else:
            row = line(self.col)
        self.views = []
        self.labels = []
        for name in names:
            box = W.QVBoxLayout()
            if compact:
                page = W.QWidget()
                page.setLayout(box)
                tabs.addTab(page, name)
            else:
                row.addLayout(box, 1)
            caption = label(name, "section")
            box.addWidget(caption)
            view = Viewport()
            view.setMinimumSize(230, 180)
            view.setAccessibleName(name)
            box.addWidget(view, 1)
            self.views.append(view)
            self.labels.append(caption)

    def display(self, frames):
        for view, frame in zip(self.views, frames, strict=True):
            view.display(frame)

    def recipe(self):
        g = self.guide
        self.col.addWidget(
            label("   •   ".join(f"{k}   /   {v}" for k, v in g.boundaries.items()), "section")
        )
        text = W.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(json.dumps(g.plan["recipe"], indent=2))
        self.col.addWidget(text)
        self.note.setText(
            "The torus wraps at both edges. The wall treats every cell outside the grid as empty. Both start from the same glider."
        )

    def fixture(self):
        self.panes(["Torus   /   tick 4", "Wall   /   tick 4"])
        lanes = sorted(self.guide.timeline.lanes, key=lambda l: l.row["treatment"])
        self.display([l.recorded(4) for l in lanes])
        row = line(self.col)
        row.addWidget(
            label("L1   ·   " + "   ".join(str(tuple(p)) for p in self.guide.fixture), "section")
        )
        row.addStretch()
        for factor, title in [(0.8, "Zoom out"), (1.25, "Zoom in")]:
            row.addWidget(button(title, lambda f=factor: [v.magnify(f) for v in self.views]))
        self.note.setText(
            "Both grids match L1. Select a cell, change scale, then inspect it again. Coordinates start at (0, 0)."
        )
        for view in self.views:
            view.inspected.connect(self.note.setText)

    def analysis(self):
        g = self.guide
        chart = Series()
        chart.load(g.tracks)
        self.col.addWidget(chart)
        self.panes([l.row["treatment"].title() for l in g.timeline.lanes])
        row = line(self.col)
        self.slider = W.QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Timeline tick")
        self.slider.setRange(0, 48)
        row.addWidget(self.slider, 1)

        def move(t):
            chart.first = chart.last = chart.cursor = t
            chart.update()
            self.display(g.timeline.frames(t) or [None, None])
            for name, lane in zip(self.labels, g.timeline.lanes, strict=True):
                name.setText(f"{lane.row['treatment'].title()}   ·   {lane.count(t)} live")
            source = "recorded grids" if t in g.timeline.saved else "counts only · no saved grid"
            self.note.setText(
                f"Tick {t}   /   {source}     •     First count difference at 25. First recorded grid difference at 28."
            )

        self.slider.valueChanged.connect(move)
        chart.brushed.connect(lambda a, b, lane: self.slider.setValue(b))
        for t in (25, 28):
            row.addWidget(button(f"Tick {t}", lambda v=t: self.slider.setValue(v)))
        self.slider.setValue(24)

    def choose(self):
        g = self.guide
        self.panes(["Torus   /   recorded tick 24"])
        self.display([g.pin])
        view = self.views[0]
        self.cells = W.QComboBox()
        self.cells.setAccessibleName("Occupied cell to clear")
        self.cells.addItem("Select an occupied cell on the grid or here")
        for cell in coordinates(g.pin):
            self.cells.addItem(str(cell), cell)
        self.col.addWidget(self.cells)

        def select():
            view.selection = self.cells.currentData()
            view.update()
            self.next.setEnabled(bool(view.selection))

        def pick(_):
            self.cells.setCurrentIndex(
                self.cells.findText(str(view.selection))
                if view.selection in coordinates(g.pin)
                else 0
            )

        self.cells.currentIndexChanged.connect(select)
        if "cell" in g.state:
            self.cells.setCurrentIndex(self.cells.findText(str(tuple(g.state["cell"]))))
            self.cells.setEnabled(False)
        else:
            view.inspected.connect(pick)
            self.next.setEnabled(False)
        self.note.setText(
            "Control continues unchanged. Sham writes 1 back to the live cell. The edit writes 0. The fork records your coordinates."
        )

    def compare(self):
        g = self.guide
        self.panes(["Control", "Sham", "Cleared  " + str(tuple(g.state["cell"]))])

        def show(t):
            frames = g.comparison.frames(t)
            self.display(frames)
            different, _ = g.comparison.difference(frames)
            self.note.setText(
                f"Tick {t}   ·   Control and sham match exactly. Edited grid differs from control at {different} site(s)."
            )

        row = line(self.col)
        for t in (24, 28):
            row.addWidget(
                button(
                    "Effective edit   /   24" if t == 24 else "Four steps later   /   28",
                    lambda v=t: show(v),
                )
            )
        show(24)

    def preview(self):
        self.panes(["Source   /   tick 4", "Empty torus + glider   /   tick 0"])
        self.display([self.guide.original, self.guide.transfer.restored[0]])
        self.note.setText(
            "Museum saved the original five cells. Shift the glider two right and one down in an empty 11 × 9 torus. Compare after four steps."
        )

    def links(self):
        g = self.guide
        self.panes(["Original   /   tick 8", "Restored   /   tick 4"])
        self.display([g.torus.recorded(8), g.transfer.restored[4]])
        row = line(self.col)
        for i, title in [(0, "Recipe"), (2, "Timeline"), (4, "Fork"), (5, "Transfer")]:
            row.addWidget(button(title, lambda v=i: self.page(v)))
        self.note.setText(
            "All 99 cells match after translation by (+2, +1). The report includes the recipe, counts, commands, frame digests and Museum receipt."
        )
