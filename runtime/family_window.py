"""Interactive CPU launches using the installed headless catalog."""

import json

from PySide6 import QtWidgets as W
from PySide6.QtCore import QProcess

from .families import PROVIDERS, inventory


class ObservationTable(W.QWidget):
    def __init__(self):
        super().__init__()
        self.cost = W.QLabel()
        self.resources = W.QLabel()
        self.resources.setWordWrap(True)
        self.table = W.QTableWidget()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        layout = W.QVBoxLayout(self)
        layout.addWidget(self.cost)
        layout.addWidget(self.resources)
        layout.addWidget(self.table)

    def populate(self, view):
        work = view["work"]
        self.cost.setText(
            f"{work['unit'].capitalize()}   •   {work['observed']:,} observed   /   {work['bound']:,} upper bound"
        )
        resources = view["resources"]
        plan = resources["plan"]
        self.resources.setText(
            f"Estimated workspace {plan['workspace_bytes']:,} B   •   Trace {resources['trace_bytes']:,} / {plan['trace_bytes_bound']:,} B"
        )
        self.resources.setToolTip("\n".join(f"{k}  {v:,} B" for k, v in plan["buffers"].items()))
        rows = view["rows"]
        columns = list(rows[0])
        self.table.clear()
        self.table.setColumnCount(len(columns))
        self.table.setRowCount(len(rows))
        self.table.setHorizontalHeaderLabels([k.replace("_", " ").capitalize() for k in columns])
        for i, row in enumerate(rows):
            for j, key in enumerate(columns):
                value = str(row[key])
                cell = W.QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(i, j, cell)
        self.table.resizeColumnsToContents()
        for j in range(len(columns)):
            self.table.setColumnWidth(j, min(210, max(95, self.table.columnWidth(j))))
        self.table.scrollToTop()


class FamilyWindow(W.QDialog):
    def __init__(self, binary, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Studio • Substrate examples")
        self.resize(690, 460)
        self.cards = inventory()
        layout = W.QVBoxLayout(self)
        self.choice = W.QComboBox()
        for card in self.cards:
            self.choice.addItem(f"{card['id']}   {card['family']}")
        self.backend = W.QComboBox()
        self.backend.setAccessibleName("Substrate backend")
        self.binary = binary
        self.backend.currentIndexChanged.connect(self.provider_changed)
        self.run = W.QPushButton("Run CPU example")
        self.status = W.QLabel()
        self.report = W.QPlainTextEdit()
        self.report.setReadOnly(True)
        self.tabs = W.QTabWidget()
        self.tabs.addTab(self.report, "Receipt")
        self.reference = ObservationTable()
        self.control = ObservationTable()
        self.tabs.addTab(self.reference, "Example")
        self.tabs.addTab(self.control, "Null")
        self.diagnostic = W.QLabel()
        self.diagnostic.setWordWrap(True)
        for widget in (
            self.choice,
            self.backend,
            self.run,
            self.status,
            self.tabs,
            self.diagnostic,
        ):
            layout.addWidget(widget)
        self.process = QProcess(self)
        self.process.setProgram(str(binary / "biosphere"))
        self.process.finished.connect(self.complete)
        self.process.errorOccurred.connect(self.failed)
        self.choice.currentIndexChanged.connect(self.preview)
        self.run.clicked.connect(self.launch)
        self.preview()

    def reset_views(self):
        self.tabs.setCurrentIndex(0)
        for i in (1, 2):
            self.tabs.setTabVisible(i, False)
        self.diagnostic.clear()

    def preview(self):
        family = PROVIDERS.get(self.cards[self.choice.currentIndex()]["id"])
        self.backend.blockSignals(True)
        self.backend.clear()
        self.backend.addItem("CPU", "cpu")
        if family:
            for provider in ("metal", "cuda", "rocm"):
                if (self.binary / f"biosphere-{family}-{provider}").is_file():
                    self.backend.addItem(provider.upper(), provider)
        self.backend.blockSignals(False)
        self.backend.setVisible(bool(family))
        self.provider_changed()

    def provider_changed(self):
        self.run.setText(f"Run {self.backend.currentText()} example")
        self.reset_views()
        self.status.setText("Expected observations • Temporary files are discarded after the run")
        self.report.setPlainText(json.dumps(self.cards[self.choice.currentIndex()], indent=2))

    def busy(self, active):
        self.choice.setEnabled(not active)
        self.backend.setEnabled(not active)
        self.run.setEnabled(not active)

    def launch(self):
        self.busy(True)
        self.reset_views()
        self.report.clear()
        key = self.cards[self.choice.currentIndex()]["id"]
        self.status.setText(f"Running {key} on {self.backend.currentText()}…")
        self.process.setArguments(
            ["project", "families", "--run", key, "--backend", self.backend.currentData()]
        )
        self.process.start()

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.status.setText(self.process.errorString())
            self.busy(False)

    def complete(self, code, status):
        ok = code == 0 and status == QProcess.NormalExit
        self.status.setText(f"Verified on {self.backend.currentText()}" if ok else "Example failed")
        output = self.process.readAllStandardOutput() if ok else self.process.readAllStandardError()
        self.report.setPlainText(bytes(output).decode(errors="replace"))
        if ok:
            card = json.loads(bytes(output))[0]
            self.reference.populate(card["view"])
            self.control.populate(card["null_view"])
            self.tabs.setTabText(2, "Null • " + card["control"])
            for i in (1, 2):
                self.tabs.setTabVisible(i, True)
            self.tabs.setCurrentIndex(1)
            self.diagnostic.setText("Invalid input rejected • " + card["diagnostic"])
        self.busy(False)

    def done(self, result):
        if self.process.state() == QProcess.NotRunning:
            super().done(result)
