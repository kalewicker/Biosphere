"""Controls for the one worker pinned to a Laboratory window."""

import time

from PySide6 import QtWidgets as W
from PySide6.QtGui import QKeySequence, QShortcut

from . import controls
from .studio import ERRORS
from .studio_window import button, label


class WorkerPanel(W.QFrame):
    def __init__(self, lab):
        super().__init__(lab)
        self.lab = lab
        self.setObjectName("card")
        layout = W.QHBoxLayout(self)
        self.note = label("", "muted", True)
        layout.addWidget(self.note, 1)
        self.actions = {}
        for name, title in [
            ("step", "Step"),
            ("pace", "Run at 5 Hz"),
            ("pause", "Pause worker"),
            ("resume", "Full speed"),
        ]:
            btn = button(title, lambda action=name: self.issue(action), name == "pace")
            layout.addWidget(btn)
            self.actions[name] = btn
        self.rate = W.QComboBox()
        self.rate.setAccessibleName("Live preview rate")
        for fps in (5, 2, 1):
            self.rate.addItem(f"Preview {fps} Hz", fps)
        layout.addWidget(self.rate)
        self.step = QShortcut(QKeySequence("."), lab)
        self.toggle = QShortcut(QKeySequence("Space"), lab)
        self.step.activated.connect(self.actions["step"].click)
        self.toggle.activated.connect(
            lambda: self.actions["pace" if self.actions["pace"].isEnabled() else "pause"].click()
        )
        self.view = None
        self.preview_hash = None
        self.next_preview = 0
        self.waiting = None
        self.pending_since = None
        self.receipt = ""
        self.hide()
        self.disable()

    def disable(self):
        for btn in self.actions.values():
            btn.setEnabled(False)
        self.step.setEnabled(False)
        self.toggle.setEnabled(False)

    def issue(self, action):
        self.disable()
        try:
            self.waiting = controls.send(self.lab.entry, self.lab.row, self.view, action)
            self.note.setText(f"Pending   ·   {action} requested at {self.waiting['requested']}")
        except ERRORS as error:
            self.lab.statusBar().showMessage(str(error))

    def update_status(self):
        lab = self.lab
        self.view = controls.status(lab.entry, lab.row)
        view = self.view
        if not view:
            self.disable()
            self.hide()
            if self.waiting and self.lab.row["sealed"]:
                self.lab.statusBar().showMessage(
                    "Worker sealed. Check command receipts for " + self.waiting["id"]
                )
                self.waiting = None
            return
        self.show()
        state = view["state"]
        follow = lab.follow.isChecked()
        if "last" in view:
            last = view["last"]
            self.receipt = f"{last['action'].title()}   ·   Requested {last['requested']}   /   Effective {last['effective']}"
            if self.waiting and self.waiting["id"] == last["id"]:
                self.waiting = None
        if "pending" in view:
            pending = view["pending"]
            state = "pending"
            if not self.pending_since or self.pending_since[0] != pending["id"]:
                self.pending_since = (pending["id"], time.monotonic())
            if time.monotonic() - self.pending_since[1] > 3:
                state = "unknown"
            self.note.setText(
                f"{state.title()}   ·   {pending['action']} requested at {pending['requested']}   ·   {pending['id'][:8]}"
            )
        else:
            self.note.setText(self.receipt or "Worker paused   ·   Wall limit still applies")
        lab.state.setText(
            ("WORKER" if follow else "HISTORY   /   WORKER")
            + f"   ·   {state.upper()}   ·   {view['tick']}"
        )
        for name, btn in self.actions.items():
            valid = (
                name == "resume"
                and state in ("paused", "paced")
                or name in ("step", "pace")
                and state == "paused"
                or name == "pause"
                and state in ("paced", "running")
            )
            btn.setEnabled(follow and valid and (name == "resume" or view["revision"] < 511))
        self.step.setEnabled(self.actions["step"].isEnabled())
        self.toggle.setEnabled(
            self.actions["pace"].isEnabled() or self.actions["pause"].isEnabled()
        )

    def wants_frame(self):
        return self.view and self.lab.follow.isChecked() and "sha256" in self.view

    def fetch(self, now):
        if self.preview_hash != self.view["sha256"] and (
            now >= self.next_preview or self.view["state"] == "paused"
        ):
            self.next_preview = now + 1 / self.rate.currentData()
            self.lab.pending = self.lab.pool.submit(self.read, self.view)

    def read(self, view):
        try:
            return view, controls.preview(self.lab.entry, self.lab.row, view)
        except FileNotFoundError:
            return view, None
