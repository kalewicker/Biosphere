"""Browse saved results without opening a project or executing Markdown."""

import json
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtGui import QPixmap

from .desktop import dialog_body
from .notebook import Notebook, freeze, visual_copy
from .studio import ERRORS
from .studio_window import button, label, line
from .visual import Store


def summary(data):
    q = data["query"]
    b = data["bookmark"]
    first, end = q["window"]
    return (
        f"{q['task']}   /   {q['observer']}   ·   {q['cohort']}   ·   {first} through {end - 1}\n"
        f"Bookmark at {b['start']}   /   {b['treatment']}   ·   seed {b['seed']}   ·   {b['status']}   ·   {b['value']} {b['units']}\n"
        f"Project attempt {q['project_attempt']}   /   Worker {b['attempt_id']}"
    )


def field(widget, name):
    widget.setAccessibleName(name)
    if isinstance(widget, W.QLineEdit):
        widget.setPlaceholderText(name)
    return widget


class Editor(W.QDialog):
    def __init__(self, parent, book, data, image, key=None, note=None):
        super().__init__(parent)
        self.book, self.data, self.image, self.key = book, data, image, key
        self.setWindowTitle("Revise note" if key else "New research note")
        self.resize(780, 560)
        layout = dialog_body(self)
        layout.addWidget(label("Frozen analysis", "title"))
        layout.addWidget(label(summary(data), "muted", True))
        self.title = field(W.QLineEdit(), "Title")
        self.author = field(W.QLineEdit(), "Author")
        self.tags = field(W.QLineEdit(), "Tags, separated by commas")
        self.body = field(W.QPlainTextEdit(), "Markdown")
        self.body.setTabChangesFocus(True)
        self.body.setPlaceholderText("Write your observation in Markdown…")
        for w in [self.title, self.author, self.tags, self.body]:
            layout.addWidget(w)
        if note:
            self.title.setText(note["title"])
            self.author.setText(note["author"])
            self.tags.setText(", ".join(note["tags"]))
            self.body.setPlainText(note["markdown"])
        else:
            self.marks = field(W.QComboBox(), "Optional Visual Life attachment")
            self.marks.addItem("No additional Visual Life bookmark")
            for uid, name in Store(book.library).entries():
                if uid != "latest":
                    self.marks.addItem(name, uid)
            layout.addWidget(self.marks)
        self.status = label("", "muted", True)
        layout.addWidget(self.status)
        row = line(layout)
        row.addStretch()
        row.addWidget(button("Cancel", self.reject))
        self.save = button("Save revision" if key else "Save note", self.commit, True)
        row.addWidget(self.save)

    def commit(self):
        try:
            args = {"parent": self.key}
            if self.key is None:
                uid = self.marks.currentData()
                mark = (
                    visual_copy(self.book.library, uid, self.marks.currentText()) if uid else None
                )
                args.update(evidence=dict(self.data, visual=mark), image=self.image)
            self.saved = self.book.save(
                self.title.text(),
                self.author.text(),
                self.tags.text().split(","),
                self.body.toPlainText(),
                **args,
            )
            self.accept()
        except ERRORS as exc:
            self.status.setText(str(exc))


def annotate(dialog, library):
    try:
        image = dialog.chart.image(dialog.interval)
        data = freeze(
            dialog.interval,
            dialog.dataset.provenance,
            dialog.cohort.currentText(),
            dialog.chart.cursor,
            dialog.lane,
            image,
        )
        editor = Editor(dialog, Notebook(library), data, image)
        if editor.exec():
            Reader(dialog, library, editor.saved).exec()
    except ERRORS as exc:
        W.QMessageBox.warning(dialog, "Notebook", str(exc))


class Reader(W.QDialog):
    def __init__(self, parent, library, key=None):
        super().__init__(parent)
        self.book = Notebook(library)
        self.setWindowTitle("Research notebook")
        self.resize(970, 740)
        layout = dialog_body(self)
        header = line(layout)
        header.addWidget(label("Research notebook", "title"))
        header.addStretch()
        header.addWidget(button("Export entire notebook", self.export))
        layout.addWidget(
            label(
                "Private library   /   Add a note from a sealed selection in Analysis. Export includes all revisions and attachments.",
                "muted",
                True,
            )
        )
        self.search = field(W.QLineEdit(), "Search title, tags, author or Markdown")
        layout.addWidget(self.search)
        self.entries = field(W.QComboBox(), "Saved revisions")
        self.entries.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.entries)
        self.info = label("", "muted", True)
        layout.addWidget(self.info)
        self.tabs = W.QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.text = field(W.QPlainTextEdit(), "Saved Markdown")
        self.text.setReadOnly(True)
        self.text.setTabChangesFocus(True)
        self.tabs.addTab(self.text, "Note")
        self.plot = W.QLabel()
        self.plot.setAccessibleName("Frozen plot")
        self.tabs.addTab(self.plot, "Plot")
        self.records = field(W.QPlainTextEdit(), "Frozen query, bookmark and samples")
        self.records.setReadOnly(True)
        self.records.setTabChangesFocus(True)
        self.tabs.addTab(self.records, "Evidence")
        self.status = label("", "muted", True)
        layout.addWidget(self.status)
        row = line(layout)
        self.revise = button("Revise note", self.edit)
        row.addWidget(self.revise)
        row.addStretch()
        row.addWidget(button("Close", self.reject))
        self.entries.currentIndexChanged.connect(self.read)
        self.search.textChanged.connect(lambda: self.refresh())
        self.refresh(key)

    def refresh(self, key=None):
        self.entries.blockSignals(True)
        self.entries.clear()
        try:
            for uid, n in self.book.entries(self.search.text()):
                self.entries.addItem(
                    f"{n['title']}   /   {n['author']}   ·   {n['created'][:19]} UTC   ·   {uid[:10]}",
                    uid,
                )
            self.entries.setCurrentIndex(self.entries.findData(key) if key else 0)
        except ERRORS as exc:
            self.entries.clear()
            self.status.setText(str(exc))
        finally:
            self.entries.blockSignals(False)
        self.read()

    def read(self):
        self.tabs.setCurrentIndex(0)
        self.revise.setEnabled(False)
        self.text.clear()
        self.records.clear()
        self.plot.clear()
        self.info.setText("No matching notes")
        key = self.entries.currentData()
        if not key:
            return
        try:
            note, data, image = self.book.open(key)
            pix = QPixmap()
            if not pix.loadFromData(image, "PNG"):
                raise ValueError("Unreadable chart")
            self.plot.setPixmap(pix)
            self.text.setPlainText(note["markdown"])
            self.info.setText(summary(data) + "\nTags   /   " + ", ".join(note["tags"]))
            self.records.setPlainText(
                json.dumps({"id": key, "note": note, "evidence": data}, indent=2)
            )
            self.status.setText("Frozen result   ·   No live query")
            self.revise.setEnabled(True)
        except ERRORS as exc:
            self.status.setText(str(exc))

    def edit(self):
        key = self.entries.currentData()
        try:
            note, data, image = self.book.open(key)
            editor = Editor(self, self.book, data, image, key, note)
            if editor.exec():
                self.search.clear()
                self.refresh(editor.saved)
        except ERRORS as exc:
            self.status.setText(str(exc))

    def export(self):
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Export all private notebook entries", "notebook.zip", "ZIP (*.zip)"
        )
        if path:
            try:
                self.book.export(Path(path))
                self.status.setText(f"Saved notebook to {path}")
            except ERRORS as exc:
                self.status.setText(str(exc))
