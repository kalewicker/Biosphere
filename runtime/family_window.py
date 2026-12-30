"""Interactive CPU launches using the installed headless catalog."""

import json

from PySide6 import QtWidgets as W
from PySide6.QtCore import QProcess

from .families import inventory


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
        self.run = W.QPushButton("Run CPU example")
        self.status = W.QLabel()
        self.report = W.QPlainTextEdit()
        self.report.setReadOnly(True)
        for widget in (self.choice, self.run, self.status, self.report):
            layout.addWidget(widget)
        self.process = QProcess(self)
        self.process.setProgram(str(binary / "biosphere"))
        self.process.finished.connect(self.complete)
        self.process.errorOccurred.connect(self.failed)
        self.choice.currentIndexChanged.connect(self.preview)
        self.run.clicked.connect(self.launch)
        self.preview()

    def preview(self):
        self.status.setText("Expected observations • Temporary files are discarded after the run")
        self.report.setPlainText(json.dumps(self.cards[self.choice.currentIndex()], indent=2))

    def busy(self, active):
        self.choice.setEnabled(not active)
        self.run.setEnabled(not active)

    def launch(self):
        self.busy(True)
        self.report.clear()
        key = self.cards[self.choice.currentIndex()]["id"]
        self.status.setText(f"Running {key} on CPU…")
        self.process.setArguments(["project", "families", "--run", key])
        self.process.start()

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.status.setText(self.process.errorString())
            self.busy(False)

    def complete(self, code, status):
        ok = code == 0 and status == QProcess.NormalExit
        self.status.setText("Verified on CPU" if ok else "Example failed")
        output = self.process.readAllStandardOutput() if ok else self.process.readAllStandardError()
        self.report.setPlainText(bytes(output).decode(errors="replace"))
        self.busy(False)

    def done(self, result):
        if self.process.state() == QProcess.NotRunning:
            super().done(result)
