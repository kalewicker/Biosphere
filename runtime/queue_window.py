"""Local experiment queue. Selection follows job identities across snapshots."""

import time
from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtWidgets as W
from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelectionModel,
    QSortFilterProxyModel,
    Qt,
    QTimer,
)

from . import queue_view
from .desktop import dialog_body
from .studio import ERRORS
from .studio_window import button, label, line

FIELDS = (
    "task",
    "state",
    "profile",
    "treatment",
    "seed",
    "backend",
    "host",
    "device",
    "disk",
    "attempts",
    "id",
)
HEADERS = (
    "Task",
    "State",
    "Profile",
    "Treatment",
    "Seed",
    "Backend",
    "Host MiB",
    "Device MiB",
    "Disk MiB",
    "Attempts",
    "ID",
)


class Jobs(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent):
        return 0 if parent.isValid() else len(FIELDS)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return HEADERS[section]

    def data(self, index, role):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        field = FIELDS[index.column()]
        if role == Qt.UserRole:
            return row["id"]
        if role == Qt.ToolTipRole:
            return str(row[field])
        if role == Qt.DisplayRole:
            return row[field][:12] if field == "id" else row[field]


class QueueWindow(W.QDialog):
    def __init__(self, parent, library, entry):
        super().__init__(parent)
        self.library, self.entry = library, entry
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.valid = False
        self.last_seen = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Experiment queue")
        self.resize(1060, 620)
        self.setObjectName("base")
        layout = dialog_body(self)
        top = line(layout)
        top.addWidget(label("Experiment queue", "title"))
        top.addStretch()
        self.mode = W.QComboBox()
        self.mode.addItems(["Project tasks", "Interactive workers"])
        self.mode.setAccessibleName("Queue scope")
        top.addWidget(self.mode)
        self.filter = W.QLineEdit()
        self.filter.setPlaceholderText("Filter visible jobs")
        self.filter.setClearButtonEnabled(True)
        self.filter.setAccessibleName("Filter jobs")
        top.addWidget(self.filter)
        self.quota = label(entry["name"], "muted", True)
        layout.addWidget(self.quota)
        self.jobs = Jobs(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.jobs)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.table = W.QTableView()
        self.table.setAccessibleName("Experiment jobs")
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.AscendingOrder)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnWidth(0, 170)
        for i in range(4, 10):
            self.table.setColumnWidth(i, 82)
        layout.addWidget(self.table, 1)
        self.timeline_title = label("", "muted", True)
        layout.addWidget(self.timeline_title)
        self.timeline = W.QTableWidget(0, 4)
        self.timeline.setAccessibleName("Dated events")
        self.timeline.setHorizontalHeaderLabels(["Tick", "Order", "Event", "Value"])
        self.timeline.horizontalHeader().setSectionResizeMode(2, W.QHeaderView.Stretch)
        self.timeline.verticalHeader().hide()
        self.timeline.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.timeline.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.timeline.setAlternatingRowColors(True)
        self.timeline.setMaximumHeight(210)
        self.shown_timeline = None
        layout.addWidget(self.timeline)
        self.health = label("Connecting…", "muted", True)
        layout.addWidget(self.health)
        toolbar = line(layout)
        self.count = label("")
        toolbar.addWidget(self.count)
        toolbar.addStretch()
        self.buttons = {}
        for action, title in [
            ("hold", "Pause selected"),
            ("release", "Resume selected"),
            ("retry", "Retry"),
            ("cancel", "Cancel tasks"),
            ("pause", "Pause workers"),
            ("resume", "Resume workers"),
        ]:
            control = button(title, lambda a=action: self.apply(a))
            toolbar.addWidget(control)
            self.buttons[action] = control
        self.log = W.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setAccessibleName("Selection and command log")
        self.log.setMaximumHeight(130)
        layout.addWidget(self.log)
        self.receipt = ""
        self.filter.textChanged.connect(self.search)
        self.table.selectionModel().selectionChanged.connect(self.update_actions)
        self.mode.currentIndexChanged.connect(self.switch)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.shutdown)
        self.timer.start(200)
        self.switch()

    def shutdown(self):
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def workers(self):
        return self.mode.currentIndex() == 1

    def search(self, text):
        self.table.clearSelection()
        self.proxy.setFilterFixedString(text)
        self.update_actions()

    def switch(self):
        self.valid = False
        self.receipt = ""
        self.last_seen = None
        self.error = None
        self.replace([])
        self.filter.clear()
        self.health.setText("Connecting…")
        self.next = 0
        self.poll()

    def selected(self):
        return [
            self.jobs.rows[self.proxy.mapToSource(i).row()]
            for i in self.table.selectionModel().selectedRows()
        ]

    def replace(self, rows):
        selected = {r["id"] for r in self.selected()}
        if rows != self.jobs.rows:
            self.jobs.beginResetModel()
            self.jobs.rows = rows
            self.jobs.endResetModel()
            selection = self.table.selectionModel()
            selection.blockSignals(True)
            for i, r in enumerate(rows):
                if r["id"] in selected:
                    idx = self.proxy.mapFromSource(self.jobs.index(i, 0))
                    if idx.isValid():
                        selection.select(idx, QItemSelectionModel.Select | QItemSelectionModel.Rows)
            selection.blockSignals(False)
        self.update_actions()

    def show_events(self, rows):
        run = rows[0].get("timeline") if len(rows) == 1 and not self.error else None
        self.timeline_title.setVisible(run is not None)
        self.timeline.setVisible(run is not None)
        if run == self.shown_timeline:
            return
        self.shown_timeline = run
        self.timeline.setRowCount(0)
        if run is None:
            return
        events = run["events"]
        self.timeline_title.setText(
            f"Event timeline   ·   ticks {run['first']}–{run['last']}   ·   {len(events)} events"
        )
        self.timeline.setRowCount(len(events))
        for i, event in enumerate(events):
            for j, field in enumerate(("tick", "ordinal", "kind", "value")):
                self.timeline.setItem(i, j, W.QTableWidgetItem(str(event[field])))
        self.timeline.resizeColumnToContents(3)

    def update_actions(self):
        rows = self.selected()
        self.show_events(rows)
        self.count.setText(f"{len(rows)} selected   /   {self.proxy.rowCount()} visible")
        actions = queue_view.actions(rows, self.workers()) if self.valid else set()
        for name, btn in self.buttons.items():
            btn.setVisible(self.workers() == (name in ("pause", "resume")))
            btn.setEnabled(name in actions)
        lines = ["Last action  ·  " + self.receipt] if self.receipt else []
        for row in rows:
            lines.append(f"{row['task']}   ·   {row['state']}   ·   {row['id']}")
            if row["waiting"]:
                lines.append("Waiting for " + ", ".join(row["waiting"]))
            if row.get("block_reason"):
                lines.append(row["block_reason"])
            if "row" in row:
                target = row["target"]
                lines.append(f"Worker {row['row']['worker']}   ·   tick {target['tick']}")
                if "pending" in target:
                    p = target["pending"]
                    lines.append(f"Pending {p['action']} at {p['requested']} · {p['id']}")
                if "last" in target:
                    p = target["last"]
                    lines.append(
                        f"{p['action']} requested at {p['requested']} · effective at {p['effective']} · {p['id']}"
                    )
            else:
                for i, a in enumerate(row["history"], 1):
                    reason = a.get("reason", "")
                    lines.append(
                        f"Attempt {i} of {row['limit']}   ·   {a['id'][:12]}   ·   {a['state']}   {reason}"
                    )
                if row["retry_block"]:
                    lines.append(row["retry_block"])
        content = "\n".join(lines)
        if self.log.toPlainText() != content:
            self.log.setPlainText(content)

    def poll(self):
        now = time.monotonic()
        if self.future and self.future.done():
            future, self.future = self.future, None
            if self.scope == self.workers():
                try:
                    data = future.result()
                    self.present(data)
                    self.last_seen = now
                except ERRORS as exc:
                    self.valid = False
                    self.error = str(exc)
                    self.update_actions()
        if not self.valid and self.error:
            age = f" · last seen {int(now - self.last_seen)} s ago" if self.last_seen else ""
            self.health.setText(f"Disconnected{age} · {self.error}")
        if not self.future and now >= self.next:
            self.scope = self.workers()
            selection = self.selected()
            requested = selection[0]["id"] if len(selection) == 1 else None
            self.future = self.pool.submit(
                queue_view.snapshot, self.library, self.entry, self.scope, requested
            )
            self.next = now + 1

    def present(self, data):
        self.valid = not data["archived"]
        self.error = None
        limits = data["limits"]
        if limits:
            self.quota.setText(
                f"{self.entry['name']}   /   Local host   ·   {limits['slots']} slots   ·   {limits['host_mib']} MiB host   ·   {limits['device_mib']} MiB device   ·   {limits['disk_mib']} MiB disk"
            )
        status = (
            "Archived · read only"
            if not self.valid
            else "Project admission paused"
            if data["paused"]
            else "Connected"
        )
        hint = (
            "Only active interactive workers appear here. Wall limits still apply."
            if self.workers()
            else "Pause holds queued tasks. Use Interactive workers for live controls."
        )
        self.health.setText(f"{status}   /   {hint}")
        self.replace(data["rows"])

    def apply(self, action):
        rows = self.selected()
        workers = self.workers()
        if not self.valid or action not in queue_view.actions(rows, workers):
            return
        if action in ("cancel", "retry"):
            message = "\n".join(f"{r['task']} · {r['id'][:12]}" for r in rows)
            if (
                W.QMessageBox.question(
                    self, "Confirm queue change", f"{action.title()} {len(rows)} tasks?\n{message}"
                )
                != W.QMessageBox.Yes
            ):
                return
        try:
            self.receipt = queue_view.issue(self.library, self.entry, action, rows, workers)
        except ERRORS as exc:
            self.receipt = str(exc)
        # Discard observations started before the command, including pending ones.
        self.scope = None
        self.valid = False
        self.update_actions()
        self.next = 0
        self.poll()
