"""Studio's horizontal Life timeline."""

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor

from .desktop import dialog_body
from .studio import ERRORS
from .studio_window import button, label
from .timeline import Timeline
from .viewport import Viewport


class TimelineWindow(W.QDialog):
    def __init__(self, lab):
        super().__init__(lab)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.lab = lab
        model = self.model = Timeline(lab.library, lab.entry, lab.row)
        self.setWindowTitle("Life timeline")
        self.resize(990, 720)
        layout = dialog_body(self)
        tools = W.QHBoxLayout()
        layout.addLayout(tools)
        tools.addWidget(label(f"Seed {lab.row['seed']}   /   {lab.row['attempt'][:10]}", "muted"))
        tools.addStretch()
        for title, tick in [
            ("First count", model.count_change),
            ("First saved grid", model.grid_change),
        ]:
            jump = button(
                f"{title}  ·  {tick if tick is not None else 'equal'}", lambda t=tick: self.seek(t)
            )
            jump.setEnabled(tick is not None)
            tools.addWidget(jump)
        self.replay = button("Replay gap", lambda: self.render(True), True)
        tools.addWidget(self.replay)
        self.compare = button("Compare", self.show_comparison)
        tools.addWidget(self.compare)
        self.open = button("Open in Laboratory", self.open_record)
        tools.addWidget(self.open)
        self.status = label("", "muted", True)
        layout.addWidget(self.status)
        worlds = W.QHBoxLayout()
        layout.addLayout(worlds, 1)
        self.views = []
        names = []
        for lane in model.lanes:
            name = lane.row["treatment"]
            names.append(name)
            column = W.QVBoxLayout()
            worlds.addLayout(column)
            column.addWidget(label(f"{name}   /   {lane.row['worker'][:10]}", "muted"))
            view = Viewport()
            column.addWidget(view)
            self.views.append(view)
        table = self.table = W.QTableWidget(len(names) + 4, len(model.ticks))
        table.setAccessibleName("Life tracks by tick")
        table.setHorizontalHeaderLabels(list(map(str, model.ticks)))
        table.setVerticalHeaderLabels(
            [f"{name} · live" for name in names]
            + ["State", "Checkpoint", "Branch / edits", "First difference"]
        )
        table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(W.QAbstractItemView.SelectColumns)
        table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        table.horizontalHeader().setDefaultSectionSize(74)
        table.horizontalHeader().sectionClicked.connect(lambda col: self.seek(model.start + col))
        saved = set(model.saved)
        pins = set(model.pins)
        for col, tick in enumerate(model.ticks):
            values = [str(l.count(tick)) for l in model.lanes]
            values.extend(
                [
                    "Saved" if tick in saved else "– –",
                    "◆" if tick in pins else "",
                    "▲ Fork" if tick == model.start and "journal" in model.lanes[0].trace else "",
                    " + ".join(
                        s
                        for s, t in [("Count", model.count_change), ("Grid", model.grid_change)]
                        if t == tick
                    ),
                ]
            )
            for i, value in enumerate(values):
                cell = W.QTableWidgetItem(value)
                cell.setTextAlignment(Qt.AlignCenter)
                if value == "– –":
                    cell.setBackground(QBrush(QColor("#738593"), Qt.BDiagPattern))
                if value == "▲ Fork":
                    cell.setToolTip(
                        "\n".join(
                            f"{l.row['treatment']} · {len(l.trace['journal']['commands'])} writes"
                            for l in model.lanes
                        )
                    )
                table.setItem(i, col, cell)
        table.setMinimumHeight(78 + table.verticalHeader().length())
        layout.addWidget(table)
        table.currentCellChanged.connect(lambda *_: self.render())
        self.seek(lab.target() if lab.target() in model.ticks else model.start)

    def seek(self, tick):
        self.table.setCurrentCell(0, tick - self.model.start)
        self.table.scrollToItem(self.table.currentItem(), W.QAbstractItemView.PositionAtCenter)

    def show_comparison(self):
        from .comparison_window import CompareWindow

        try:
            CompareWindow(self.lab, self.model, self.tick).exec()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def open_record(self):
        self.lab.follow.setChecked(False)
        self.lab.slider.setValue(self.lab.ticks.index(self.tick))
        self.accept()

    def render(self, replay=False):
        model = self.model
        tick = self.tick = model.start + self.table.currentColumn()
        self.compare.setEnabled(bool(model.fork) or tick in model.anchors and tick < model.stop)
        self.compare.setToolTip(
            "Compare E05 branches or select a shared nonfinal boundary checkpoint"
        )
        span = model.span(tick)
        self.replay.setEnabled(bool(span))
        self.open.setEnabled(False)
        for view in self.views:
            view.display(None)
        try:
            frames = model.frames(tick, replay)
            if frames:
                for view, frame in zip(self.views, frames, strict=True):
                    view.display(frame)
                detail = (
                    "Recorded grid"
                    if not span
                    else f"Replayed from ◆ {span[0]} · verified through {span[1]}"
                )
                self.open.setEnabled(not span and tick in self.lab.ticks)
            else:
                cost = (
                    f"Replay available · {(span[1] - span[0]) * model.size:,} cell updates"
                    if span
                    else "Verified replay unavailable"
                )
                detail = f"Grid gap · nearest saved tick {model.nearest(tick)} · {cost}"
            self.status.setText(f"Tick {tick}   /   {detail}")
        except ERRORS as exc:
            self.status.setText(f"Tick {tick}   /   {exc}")
