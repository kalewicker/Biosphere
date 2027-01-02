"""Optional Qt 6 desktop client for the local project journal."""

import os
import platform
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QProcess, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen

from . import gallery
from .desktop import WorkspaceLayout, dialog_body
from .family_window import FamilyWindow
from .project import Project, disk_bytes
from .studio import ERRORS, Library, observe, queue_example

STYLE = """
QWidget { color:#172f34; font-size:14px; }
QMainWindow, #base { background:#f2f4f1; }
#bar { background:#163739; }
#brand {color:#fbfff9; font-size:19px; font-weight:700;}
#bar QLabel#tag {color:#a7d7cb; letter-spacing:2px;}
#card {background:#ffffff; border:1px solid #dee5df; border-radius:13px;}
QLabel#title {font-size:29px; font-weight:700;}
QLabel#section {font-size:17px; font-weight:650;}
QLabel#muted {font-size:13px;color:#526968;}
QLabel#tag {font-size:11px; font-weight:bold; color:#147564; letter-spacing:1px;}
QPushButton,QComboBox,QToolButton { background:white;border:1px solid #cedbd6;
 border-radius:7px; padding:8px 13px; font-weight:500; }
QPushButton:hover,QToolButton:hover {background:#e3f1ea;}
QPushButton#primary {background:#09695d; color:white;border-color:#09695d;}
QPushButton#primary:hover {background:#12554d;}
QPushButton#primary:disabled,QPushButton:disabled {color:#8e9e99; background:#eef0ee; border-color:#dce2df;}
QPushButton:focus,QComboBox:focus,QListWidget:focus,QToolButton:focus,Viewport:focus {border:2px solid #279987;}
QListWidget {background:#fff;border:1px solid #dde5df;border-radius:8px;outline:none;}
QListWidget::item {padding:10px; border-bottom:1px solid #edf0ec;}
QListWidget::item:selected {color:#09584f; background:#dff2eb;}
QProgressBar {background:#e4ebe7;border:0;border-radius:4px;max-height:8px;}
QProgressBar::chunk {background:#168779;border-radius:4px;}
QStatusBar {background:#e7ece7;color:#475e5b;}
QStatusBar::item {border:0;}
"""


def label(text="", style="", wrap=False):
    item = W.QLabel()
    item.setTextFormat(Qt.PlainText)
    item.setText(text)
    item.setWordWrap(wrap)
    item.setObjectName(style)
    item.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return item


def button(text, action, primary=False):
    item = W.QPushButton(text)
    item.setFocusPolicy(Qt.StrongFocus)
    if primary:
        item.setObjectName("primary")
    item.clicked.connect(lambda: action())
    item.setCursor(Qt.PointingHandCursor)
    return item


def panel(layout, weight=0):
    frame = W.QFrame()
    frame.setObjectName("card")
    layout.addWidget(frame, weight)
    col = W.QVBoxLayout(frame)
    col.setContentsMargins(18, 16, 18, 16)
    col.setSpacing(10)
    return col


def line(layout):
    row = W.QHBoxLayout()
    row.setSpacing(9)
    layout.addLayout(row)
    return row


def size(n):
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or suffix == "TiB":
            return f"{n:.1f} {suffix}"
        n /= 1024


class Pattern(W.QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setMinimumHeight(80)
        self.setAccessibleName(kind + " schematic")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#173e40"))
        p.drawRoundedRect(self.rect(), 9, 9)
        p.translate(self.width() / 2, self.height() / 2)
        if self.kind in ("adapter", "missing"):
            p.setPen(QPen(QColor("#a4ebd7"), 2))
            for i in range(1, 4):
                y = 24 * (i - 2)
                p.drawText(-68, y + 5, str(i))
                p.drawLine(-40, y, 32, y)
                p.drawLine(25, y - 5, 32, y)
                p.drawLine(25, y + 5, 32, y)
                p.drawText(52, y + 5, "?" if self.kind == "missing" and i == 2 else str(i * i))
        elif self.kind == "graph":
            pts = [(-57, 14), (-33, -20), (0, 6), (30, -17), (55, 18), (-4, 26)]
            p.setPen(QPen(QColor("#80c3ad"), 2))
            for a, b in [(0, 1), (1, 2), (2, 3), (2, 4), (3, 4), (5, 2), (0, 2)]:
                p.drawLine(*pts[a], *pts[b])
            p.setPen(Qt.NoPen)
            for i, (x, y) in enumerate(pts):
                p.setBrush(QColor("#ffd081" if i == 2 else "#a4ebd7"))
                p.drawEllipse(x - 5, y - 5, 10, 10)
        elif self.kind == "field":
            for radius, color in [
                (36, "#245655"),
                (27, "#28796b"),
                (19, "#49ab8c"),
                (12, "#92ddaa"),
                (6, "#ffdb95"),
            ]:
                p.setBrush(QColor(color))
                p.drawEllipse(-radius, -radius, radius * 2, radius * 2)
        else:
            for x in range(-5, 6):
                for y in range(-2, 3):
                    p.setBrush(
                        QColor(
                            "#b2f3c1"
                            if (x, y) in {(0, -1), (1, 0), (-1, 1), (0, 1), (1, 1)}
                            else "#295555"
                        )
                    )
                    p.drawRoundedRect(13 * x - 5, 13 * y - 5, 10, 10, 2, 2)
        p.end()


class Gallery(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.home = home
        self.items = gallery.cards()
        self.setWindowTitle("Studio • Starter gallery")
        self.setObjectName("base")
        self.resize(900, 650)
        shell = dialog_body(self)
        shell.setContentsMargins(22, 18, 22, 18)
        shell.setSpacing(14)
        shell.addWidget(label("Starter gallery", "title"))
        shell.addWidget(
            label(
                "Create a private copy. Run it from Project actions, then choose Check starter results.",
                "muted",
                True,
            )
        )
        body = line(shell)
        self.list = W.QListWidget()
        self.list.setAccessibleName("Starter studies")
        self.list.setMinimumWidth(254)
        for item in self.items:
            self.list.addItem(f"{item['id']}   {item['title']}")
        body.addWidget(self.list, 2)
        col = panel(body, 4)
        self.pattern = Pattern("life")
        self.pattern.setFixedHeight(98)
        col.addWidget(self.pattern)
        self.meta = label("", "tag", True)
        self.question = label("", "section", True)
        self.world = label("", "muted", True)
        for widget in (self.meta, self.question, self.world):
            col.addWidget(widget)
        self.lines = {}
        for key, heading in (
            ("change", "Try this"),
            ("surprise", "What to watch for"),
            ("limit", "Interpretation limit"),
            ("expected", "Expected result"),
        ):
            col.addWidget(label(heading, "tag"))
            self.lines[key] = label("", "", True)
            col.addWidget(self.lines[key])
        col.addStretch()
        row = line(shell)
        row.addWidget(label("Project-authored   ·   Local CPU studies", "muted"))
        row.addStretch()
        row.addWidget(button("Cancel", self.reject))
        self.create_button = button("Create project", lambda: home.guard(self.create), True)
        self.guide = button("Guided tutorial", lambda: home.guard(self.tutorial))
        row.addWidget(self.guide)
        row.addWidget(self.create_button)
        self.list.currentRowChanged.connect(self.select)
        self.list.setCurrentRow(0)

    def select(self, index):
        item = self.items[index]
        self.guide.setVisible(item["slug"] == "boundary")
        self.pattern.kind = item["kind"]
        self.pattern.setAccessibleName(item["title"] + " schematic")
        self.pattern.update()
        self.meta.setText(
            f"{item['id']}   ·   Revision {item['revision']}   ·   Host {item['host_mib']} MiB"
        )
        self.question.setText(item["question"])
        self.world.setText(item["world"])
        for k, widget in self.lines.items():
            widget.setText(gallery.describe(item[k]) if k == "expected" else item[k])

    def tutorial(self):
        root = self.home.destination("Create private tutorial project")
        if root:
            gallery.create(self.home.library.binary, "boundary", root)
            entry = self.home.open(root)
            self.accept()
            self.home.action(entry, "Guided tutorial")

    def create(self):
        if self.home.example(self.items[self.list.currentRow()]["slug"]):
            self.accept()


class Plot(W.QWidget):
    def __init__(self):
        super().__init__()
        self.points = []
        self.setMinimumHeight(85)
        self.setAccessibleName("Sampled values by logical tick")

    def paintEvent(self, _):
        if not self.points:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width() - 18, self.height() - 18
        p.translate(9, 9)
        values = [a["value"] if isinstance(a["value"], list) else [a["value"]] for a in self.points]
        flat = [v for row in values for v in row]
        lo, hi = min(flat), max(flat)
        p.setPen(QPen(QColor("#e4ebe6"), 1))
        for i in range(5):
            p.drawLine(0, h * i // 4, w, h * i // 4)
        start = self.points[0]["tick"]
        for series, color in zip(zip(*values), ("#08796b", "#b95528")):
            p.setPen(QPen(QColor(color), 2))
            for a, v in zip(self.points, series):
                x = int(w * (a["tick"] - start) / max(1, self.points[-1]["tick"] - start))
                y = int(h * (hi - v) / (hi - lo)) if hi != lo else h // 2
                p.drawEllipse(x - 2, y - 2, 4, 4)
        p.end()


class Home(W.QMainWindow):
    def __init__(self, library, root=None):
        super().__init__()
        self.library = library
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.selected = None
        self.archived = False
        self.cards = []
        self.labs = set()
        self.rows = []
        self.start_seq = {}
        self.pending = None
        self.version = 0
        self.setWindowTitle("Biosphere Studio")
        self.resize(1120, 810)
        base = W.QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        shell = W.QVBoxLayout(base)
        shell.setContentsMargins(0, 0, 0, 0)
        bar = W.QFrame()
        bar.setObjectName("bar")
        top = W.QGridLayout(bar)
        self.brand = label("Biosphere   /   Studio", "brand")
        self.home_title = label("Home", "title")
        top.setContentsMargins(28, 14, 28, 14)
        self.neuro = button("NeuroLab", lambda: self.guard(self.neuro_lab))
        self.visual = button("Visual Life", lambda: self.guard(self.visual_life))
        self.laws = button("Rule lab", lambda: self.guard(self.rule_lab))
        self.museum = button("Museum", lambda: self.guard(self.show_museum))
        self.atlas = button("Atlas", lambda: self.guard(self.show_atlas))
        self.trace = button("Traces", lambda: self.guard(self.show_traces))
        self.notebook = button("Notebook", lambda: self.guard(self.show_notebook))
        shell.addWidget(bar)
        body = W.QVBoxLayout()
        body.setContentsMargins(28, 16, 28, 18)
        body.setSpacing(14)
        shell.addLayout(body, 1)
        header = W.QGridLayout()
        body.addLayout(header)
        actions = []
        for title, fn in [
            ("Starter gallery", lambda: Gallery(self).exec()),
            ("Substrate examples", lambda: FamilyWindow(self.library.binary, self).exec()),
            ("Open a world", self.open_folder),
            ("Bring a simulator", self.import_worker),
            ("Import manifest", self.import_manifest),
            ("Build an experiment", self.build_experiment),
        ]:
            actions.append(button(title, lambda f=fn: self.guard(f), title == "Open a world"))
        left = W.QVBoxLayout()
        sidebar = W.QWidget()
        right = W.QVBoxLayout(sidebar)
        left.setSpacing(14)
        right.setSpacing(14)
        body.addLayout(left, 1)
        self.samples = W.QWidget()
        sample_col = W.QVBoxLayout(self.samples)
        sample_col.setContentsMargins(0, 0, 0, 0)
        sample_col.addWidget(label("Start with a model", "section"))
        tiles = line(sample_col)
        self.home_rows = [
            (
                top,
                self.brand,
                [self.neuro, self.visual, self.laws, self.museum, self.atlas, self.trace, self.notebook],
            ),
            (header, self.home_title, actions),
        ]
        self.tiles = tiles
        self.columns = None
        self.arrange(self.width())
        for name, kind, file, desc in [
            (
                "Life",
                "life",
                "boundary",
                "Follow a glider across two boundaries.\nHost limit 512 MiB",
            ),
            (
                "Gray–Scott",
                "field",
                "pulse",
                "Watch a central pulse diffuse on a torus.\nHost limit 64 MiB",
            ),
            (
                "Ordered rewrites",
                "graph",
                "competition",
                "Compare competing edge claims.\nHost limit 64 MiB",
            ),
        ]:
            card = panel(tiles, 1)
            card.addWidget(Pattern(kind))
            card.addWidget(label(name, "section"))
            card.addWidget(label(desc, "muted", True), 1)
            card.addWidget(
                button("Create project", lambda f=file: self.guard(lambda: self.example(f)))
            )
        left.addWidget(self.samples)
        recents = panel(left, 1)
        row = line(recents)
        self.list_title = label("Recent projects", "section")
        row.addWidget(self.list_title)
        row.addStretch()
        self.archive_tab = button("Archived", self.flip)
        row.addWidget(self.archive_tab)
        self.recent = W.QListWidget()
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent.setTextElideMode(Qt.ElideMiddle)
        self.recent.setAccessibleName("Local projects")
        self.recent.itemClicked.connect(lambda item: self.guard(lambda: self.open_item(item)))
        self.recent.itemActivated.connect(lambda item: self.guard(lambda: self.open_item(item)))
        recents.addWidget(self.recent)
        self.detail = panel(left, 1)
        row = line(self.detail)
        self.project_name = label("Select a project", "section")
        row.addWidget(self.project_name, 1)
        self.options = button("Project actions", lambda: self.menu())
        self.options.setEnabled(False)
        row.addWidget(self.options)
        self.detail_text = label("Open a project folder or choose an example.", "muted", True)
        self.detail.addWidget(self.detail_text)
        self.stream = W.QComboBox()
        self.stream.setAccessibleName("Task and worker attempt")
        self.stream.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.stream.currentIndexChanged.connect(lambda: self.guard(self.present))
        controls = line(self.detail)
        controls.addWidget(self.stream, 1)
        self.lab_button = button("Laboratory", lambda: self.guard(self.laboratory), True)
        controls.addWidget(self.lab_button)
        self.plot = Plot()
        self.detail.addWidget(self.plot, 1)
        self.catchup = label("", "tag", True)
        self.detail.addWidget(self.catchup)
        activity = panel(right, 1)
        activity.addWidget(label("Active work", "section"))
        self.running = W.QListWidget()
        self.running.setAccessibleName("Active jobs")
        self.running.itemActivated.connect(lambda: self.guard(self.attach))
        activity.addWidget(self.running)
        self.attach_button = button("Attach", lambda: self.guard(self.attach), True)
        activity.addWidget(self.attach_button)
        capacity = panel(right)
        capacity.addWidget(label("Project storage", "section"))
        self.space = label("No active budget", "muted", True)
        capacity.addWidget(self.space)
        self.gauge = W.QProgressBar()
        self.gauge.setTextVisible(False)
        self.gauge.setRange(0, 100)
        self.gauge.setValue(0)
        capacity.addWidget(self.gauge)
        self.budget = label("", "muted")
        self.budget.setMinimumHeight(self.budget.fontMetrics().lineSpacing() * 3 + 6)
        capacity.addWidget(self.budget)
        device = panel(right)
        device.addWidget(label("Local device", "section"))
        device.addWidget(
            label(
                f"{platform.system()} • {platform.machine()} • {os.cpu_count()} logical CPUs",
                "muted",
                True,
            )
        )
        device.addWidget(button("Run diagnostics", lambda: self.guard(self.diagnostics)))
        self.setStyleSheet(STYLE)
        self.workspace = WorkspaceLayout(self, "home", sidebar, "Activity")
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.next_poll = 0
        if root:
            self.open(root)
        self.poll()

    def arrange(self, width):
        columns = 6 if width >= 930 else 3 if width >= 620 else 2 if width >= 440 else 1
        if self.columns == columns:
            return
        self.columns = columns
        for grid, heading, buttons in self.home_rows:
            while grid.count():
                grid.takeAt(0)
            grid.addWidget(heading, 0, 0, 1, 1 if columns == 6 else columns)
            for i, control in enumerate(buttons):
                row, col = divmod(i, len(buttons) if columns == 6 else columns)
                grid.addWidget(control, row + int(columns != 6), col + int(columns == 6))
        self.tiles.setDirection(
            W.QBoxLayout.TopToBottom if width < 680 else W.QBoxLayout.LeftToRight
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "workspace"):
            self.arrange(self.workspace.tabs.width())

    def guard(self, fn):
        try:
            fn()
        except ERRORS as e:
            W.QMessageBox.warning(self, "Biosphere Studio", str(e))

    def open(self, path, relink=None):
        view = self.library.remember(path, relink)
        self.archived = bool(view["archived"])
        self.select(view["id"])
        return view

    def select(self, uid):
        self.pending = None
        if uid != self.selected:
            self.start_seq = {}
            self.rows = []
            self.present()
        self.selected = uid
        self.version += 1
        self.next_poll = 0
        self.options.setEnabled(False)

    def flip(self):
        self.archived = not self.archived
        self.select(None)

    def poll(self):
        if self.stream.view().isVisible():
            return
        if self.future and self.future.done():
            future, self.future = self.future, None
            if self.generation == self.version:
                try:
                    self.cards, self.rows = future.result()
                    self.render()
                except ERRORS as e:
                    self.statusBar().showMessage(str(e))
        if not self.future and time.monotonic() >= self.next_poll:
            self.generation = self.version
            self.future = self.pool.submit(observe, self.library, self.selected)
            self.next_poll = time.monotonic() + 1

    def current(self):
        return next((c for c in self.cards if c["id"] == self.selected), None)

    def render(self):
        self.list_title.setText("Archived projects" if self.archived else "Recent projects")
        self.archive_tab.setText("Recent" if self.archived else "Archived")
        active = self.running.currentItem()
        chosen = active.data(Qt.UserRole) if active else None
        self.recent.clear()
        self.running.clear()
        for c in self.cards:
            view = c.get("view", {})
            jobs = view.get("jobs", [])
            if bool(c["archived"]) == self.archived:
                tasks = len(jobs)
                attempts = view.get("attempts", 0)
                path = c["path"]
                if len(path) > 52:
                    path = "…" + path[-51:]
                desc = (
                    c.get("error")
                    or f"{tasks} task{'s' if tasks != 1 else ''}   ·   {attempts} attempt{'s' if attempts != 1 else ''}   ·   {path}"
                )
                item = W.QListWidgetItem(c["name"] + "\n" + desc)
                item.setData(Qt.UserRole, c["id"])
                item.setToolTip(c["path"])
                self.recent.addItem(item)
                if c["id"] == self.selected:
                    self.recent.setCurrentItem(item)
            for job in jobs:
                if job["state"] != "running":
                    continue
                beat = view["heartbeat"]
                age = max(0, int(time.time() - beat)) if beat else None
                pulse = f"{age}s ago" if beat else "unknown"
                aid = job["attempts"][-1]
                status = "Stale" if age is None or age > 6 else "Active"
                point = job.get("latest")
                mark = f"Tick {point['tick']} / {point['total']}" if point else "No sample"
                remaining = size(view["storage"]["available_bytes"])
                item = W.QListWidgetItem(
                    f"{c['name']}   ·   {job['backend'].upper()}\n{job['key']}   ·   {aid[:10]}\n{status}   ·   heartbeat {pulse}\n{mark}   ·   {remaining} available"
                )
                item.setData(Qt.UserRole, [c["id"], aid])
                item.setToolTip(aid)
                self.running.addItem(item)
                if chosen == [c["id"], aid]:
                    self.running.setCurrentItem(item)
        if not self.recent.count():
            item = W.QListWidgetItem(
                "No archived projects"
                if self.archived
                else "Open a project or choose an example to begin."
            )
            item.setFlags(Qt.NoItemFlags)
            self.recent.addItem(item)
        if self.running.count() == 0:
            item = W.QListWidgetItem("No running attempts")
            item.setFlags(Qt.NoItemFlags)
            self.running.addItem(item)
            self.attach_button.setEnabled(False)
        else:
            self.attach_button.setEnabled(True)
            if not self.running.currentItem():
                self.running.setCurrentRow(0)
        self.samples.setVisible(not self.cards or not self.selected)
        c = self.current()
        self.options.setEnabled(bool(c and "view" in c and "error" not in c))
        self.project_name.setText(c["name"][:36] if c else "Select a project")
        view = c.get("view", {}) if c else {}
        storage = view.get("storage")
        if storage:
            warning = (
                "Protected  ·  "
                if storage["protect"]
                else "Warning  ·  "
                if storage["warning"]
                else ""
            )
            self.space.setText(
                warning + f"{size(storage['used_bytes'])} used of {size(storage['budget_bytes'])}"
            )
            self.gauge.setValue(min(100, 100 * storage["used_bytes"] // storage["budget_bytes"]))
            self.budget.setText(
                f"{size(storage['available_bytes'])} available to schedule\n{size(storage['active_remaining_bytes'])} reserved for active work\n{size(storage['filesystem_free_bytes'])} free on disk"
            )
        else:
            self.gauge.setValue(0)
            self.space.setText("No active budget")
            self.budget.clear()
        error = c.get("error") if c else None
        self.statusBar().showMessage(
            error or "Closing Studio leaves running jobs active."
            if self.attach_button.isEnabled() or error
            else "Local projects   /   Read-only monitoring"
        )
        jobs = view.get("jobs", [])
        self.detail_text.setText(
            error
            or (
                "   ·   ".join(j["key"] + "  " + j["state"] for j in jobs)[:180]
                or (c and c["path"])
                or "Open a project folder or choose an example."
            )
        )
        previous = self.stream.currentData()
        self.stream.blockSignals(True)
        self.stream.clear()
        for r in self.rows:
            self.stream.addItem(
                f"{r['treatment'] or r['task']}   ·   {r['attempt'][:10]}   /   {r['worker'][:10]}",
                r["stream"],
            )
        index = self.stream.findData(previous) if previous else -1
        if self.pending:
            index = next(
                (
                    i
                    for i, r in enumerate(self.rows)
                    if r["attempt"] == self.pending and not r["sealed"]
                ),
                -1,
            )
            if index < 0:
                index = next(
                    (i for i, r in enumerate(self.rows) if r["attempt"] == self.pending), -1
                )
            if index >= 0:
                self.pending = None
        if index < 0 and not self.pending:
            index = next(
                (i for i, r in enumerate(self.rows) if len(r["points"]) > r["seen"]),
                len(self.rows) - 1,
            )
        self.stream.setCurrentIndex(index)
        self.stream.blockSignals(False)
        self.present()

    def neuro_lab(self):
        from .neuro_window import NeuroLab

        dialog = NeuroLab(self)
        dialog.exec()
        dialog.deleteLater()

    def rule_lab(self):
        from .law_window import RuleLab

        RuleLab(self).exec()

    def show_traces(self):
        from .relations_window import Inspector

        Inspector(self).exec()

    def show_atlas(self):
        from .atlas_window import Atlas

        Atlas(self).exec()

    def show_notebook(self):
        from .notebook_window import Reader

        Reader(self, self.library).exec()

    def show_museum(self):
        from .museum_window import MuseumWindow

        MuseumWindow(self, self.library).exec()

    def visual_life(self):
        from .visual_window import VisualWindow

        window = VisualWindow(self, self.library)
        self.labs.add(window)
        window.destroyed.connect(lambda: self.labs.discard(window))
        window.show()

    def laboratory(self):
        from .laboratory import Laboratory

        index = self.stream.currentIndex()
        if 0 <= index < len(self.rows):
            window = Laboratory(self.library, self.current(), self.rows[index])
            self.labs.add(window)
            window.destroyed.connect(lambda: self.labs.discard(window))
            window.show()

    def present(self):
        self.stream.setVisible(bool(self.rows))
        index = self.stream.currentIndex()
        row = self.rows[index] if 0 <= index < len(self.rows) else None
        self.lab_button.setVisible(row is not None)
        points = row["points"] if row else []
        self.plot.points = points
        self.plot.update()
        self.plot.setVisible(bool(points))
        self.catchup.clear()
        if not row:
            return
        self.stream.setToolTip(row["attempt"] + "\n" + row["worker"])
        visible = self.isVisible() and not self.isMinimized()
        start = row["seen"]
        if visible:
            start = self.start_seq.setdefault(row["stream"], start if start < len(points) else 0)
        if not points:
            self.catchup.setText("Waiting for a published sample")
            return
        last = points[-1]
        first = points[start] if len(points) > start else None
        text = (
            ("Sealed" if row["sealed"] else "Live")
            + " preview   ·   "
            + f"Tick {last['tick']} / {last['total']}   ·   Value {last['value']}"
        )
        if first and start:
            text += f"\nFirst unseen   ·   Sample {first['seq']}   ·   Tick {first['tick']}   ·   Value {first['value']}"
        self.catchup.setText(text)
        if visible and row["seen"] < len(points):
            self.library.acknowledge(row)

    def open_folder(self):
        folder = W.QFileDialog.getExistingDirectory(self, "Open a Biosphere project")
        if folder:
            self.open(folder)

    def open_item(self, item):
        if not item.data(Qt.UserRole):
            return
        entry = next(c for c in self.cards if c["id"] == item.data(Qt.UserRole))
        path = entry["path"]
        if not Path(path).exists():
            path = W.QFileDialog.getExistingDirectory(
                self, "Relink missing project by ID and journal digest"
            )
            if path:
                self.open(path, entry["id"])
        else:
            self.open(path)

    def attach(self):
        item = self.running.currentItem()
        if not item or not item.data(Qt.UserRole):
            return
        uid, aid = item.data(Qt.UserRole)
        entry = next(c for c in self.cards if c["id"] == uid)
        self.open(entry["path"])
        self.pending = aid

    def destination(self, title):
        folder = W.QFileDialog.getExistingDirectory(self, "Choose parent directory")
        if not folder:
            return None
        name, ok = W.QInputDialog.getText(self, title, "New folder name")
        if not ok:
            return None
        if not name.strip() or Path(name).name != name or name in (".", ".."):
            raise ValueError("Choose a single folder name")
        path = Path(folder) / name
        if path.exists():
            raise ValueError("Choose a new folder")
        return path

    def example(self, slug):
        root = self.destination("Create example")
        if root:
            gallery.create(self.library.binary, slug, root)
            self.open(root)
            return True
        return False

    def import_worker(self):
        recipe, _ = W.QFileDialog.getOpenFileName(self, "External study", "", "YAML (*.yaml *.yml)")
        if not recipe:
            return
        executable, _ = W.QFileDialog.getOpenFileName(self, "Choose a trusted simulator")
        if not executable:
            return
        root = self.destination("Bring a simulator")
        if root:
            queue_example(self.library.binary, root, recipe, executable)
            self.open(root)

    def build_experiment(self):
        from .builder_window import open_builder

        open_builder(self)

    def import_manifest(self):
        manifest, _ = W.QFileDialog.getOpenFileName(
            self, "Choose a trusted project manifest", "", "Project (*.json)"
        )
        if not manifest:
            return
        root = self.destination("Build an experiment")
        if root:
            Project(root, self.library.binary).submit(Path(manifest))
            self.open(root)

    def diagnostics(self):
        binary = self.library.binary
        rows = [
            subprocess.check_output(
                [binary / "biosphere", "version"], text=True, timeout=10
            ).strip(),
            platform.platform(),
        ]
        for probe in sorted(binary.glob("biosphere-probe-*")):
            p = subprocess.run([probe], capture_output=True, text=True, timeout=30, check=False)
            rows.append(
                probe.name
                + "   "
                + ("Passed" if p.returncode == 0 else "Failed")
                + "\n"
                + (p.stdout or p.stderr)[:500]
            )
        if len(rows) == 2:
            rows.append("No accelerator probes installed.")
        W.QMessageBox.information(self, "Local diagnostics", "\n\n".join(rows))

    def menu(self):
        entry = self.current()
        if not entry or "view" not in entry:
            return
        actions = W.QMenu(self)
        jobs = entry["view"]["jobs"]
        active = any(j["state"] == "running" for j in jobs)
        for name in (
            "Experiment queue",
            "Run queued tasks",
            "Start interactive",
            "Atlas results",
            "Check starter results",
            "Guided tutorial",
            "Notes",
            "Duplicate",
            "Export history",
            "Restore to recent" if entry["archived"] else "Archive",
            "Detach",
        ):
            if (
                name == "Check starter results"
                and not (Path(entry["path"]) / "starter/card.json").is_file()
            ):
                continue
            if (
                name == "Atlas results"
                and not (Path(entry["path"]) / "atlas/selection.json").is_file()
            ):
                continue
            if name == "Guided tutorial":
                card = Path(entry["path"]) / "starter/card.json"
                try:
                    expected = (gallery.BUNDLE / "boundary/card.json").read_bytes()
                    if (
                        not card.is_file()
                        or card.stat().st_size != len(expected)
                        or card.read_bytes() != expected
                    ):
                        continue
                except OSError:
                    continue
            item = actions.addAction(name)
            if name == "Check starter results":
                item.setEnabled(
                    not active and all(j["state"] not in ("queued", "held") for j in jobs)
                )
            if name in ("Run queued tasks", "Start interactive"):
                item.setEnabled(
                    not active
                    and (
                        name != "Start interactive"
                        or any(
                            j["profile"] in ("life", "field", "hypergraph")
                            and j["state"] == "queued"
                            for j in jobs
                        )
                    )
                    and not entry["archived"]
                    and any(j["state"] == "queued" for j in jobs)
                )
            if active and name in ("Duplicate", "Archive", "Export history"):
                item.setEnabled(False)
        selected = actions.exec(self.options.mapToGlobal(self.options.rect().bottomLeft()))
        if selected:
            self.guard(lambda: self.action(entry, selected.text()))

    def action(self, entry, action):
        if action == "Guided tutorial":
            from .tutorial_window import Tutorial

            Tutorial(self, entry).exec()
            return
        if action == "Experiment queue":
            from .queue_window import QueueWindow

            QueueWindow(self, self.library, entry).exec()
            return
        if action == "Detach":
            self.select(None)
            return
        if action == "Atlas results":
            from .atlas import results
            from .museum_window import show_text

            show_text(
                self, "Atlas · Final live cells at tick 48", results(self.library.project(entry))
            )
            return
        if action == "Check starter results":
            result = gallery.verify(self.library.binary, Path(entry["path"]))
            title = "Matched expected outcome" if result["passed"] else "Unexpected outcome"
            message = gallery.describe(result["observed"])
            if result["slug"] in ("missing", "capacity"):
                message += "\n\nThe original failure or stop remains in the project history."
            W.QMessageBox.information(
                self, title, message + "\n\n" + str(Path(entry["path"]) / result["report"])
            )
            return
        if action == "Notes":
            text, ok = W.QInputDialog.getMultiLineText(
                self, "Private Studio notes", entry["name"], entry["note"]
            )
            if ok:
                self.library.note(entry["id"], text)
            return
        p = self.library.project(entry)
        if action in ("Run queued tasks", "Start interactive"):
            interactive = action == "Start interactive"
            warning = (
                "\nNative workers start paused. Open Laboratory for each worker to resume. "
                "Paused time counts against the recipe wall limit. Other tasks run normally."
                if interactive
                else ""
            )
            if (
                W.QMessageBox.question(
                    self,
                    "Run trusted project?",
                    f"Run queued tasks and their configured programs in {p.root}? Only run trusted projects."
                    + warning,
                )
                != W.QMessageBox.Yes
            ):
                return
            runner = QProcess()
            runner.setProgram(str(self.library.binary / "biosphere"))
            runner.setArguments(
                ["project", "run", str(p.root)] + (["--interactive"] if interactive else [])
            )
            runner.setStandardOutputFile(QProcess.nullDevice())
            ok = runner.startDetached()
            if not ok:
                raise ValueError("Scheduler failed to launch")
        elif action == "Duplicate":
            dest = self.destination(f"Copy project data • {size(disk_bytes(p.root))}")
            if dest:
                p.duplicate(dest)
                self.open(dest)
        elif action == "Export history":
            dest = self.destination("Export study history")
            if dest:
                p.export(dest)
                W.QMessageBox.information(self, "Export complete", str(dest))
        else:
            archive = action == "Archive"
            if archive:
                refs, checkpoints, pins = self.library.archive_counts(entry)
                if (
                    W.QMessageBox.question(
                        self,
                        "Archive project?",
                        f"Hide from Recents and keep all files?\n{refs} linked copies · {checkpoints} indexed checkpoints · {pins} local pins",
                    )
                    != W.QMessageBox.Yes
                ):
                    return
            p.archive(archive)
            self.library.remember(p.root)
            self.archived = False
            self.select(None)
        self.next_poll = 0

    def closeEvent(self, event):
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        for c in self.cards:
            for j in c.get("view", {}).get("jobs", []):
                if j["state"] == "running":
                    print("Detached from", c["name"], j["key"], j["attempts"][-1], file=sys.stderr)
        event.accept()


def launch(binary, root, folder):
    app = W.QApplication(["Biosphere Studio"])
    app.setApplicationName("Biosphere Studio")
    if folder is None:
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    window = Home(Library(folder, binary), root)
    window.show()
    return app.exec()
