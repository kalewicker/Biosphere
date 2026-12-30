"""Studio projections of a single, revisioned, locally compiled recipe."""

import json
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut

from .builder import Draft, difference, encode, fields, pointer
from .desktop import dialog_body
from .plan import MIB, require
from .studio_window import button, label, line


def open_builder(home):
    from .builder import water_folder
    from .gallery import BUNDLE

    options = [
        "Open a recipe…",
        "Life boundaries",
        "Gray–Scott",
        "Ordered rewrites",
        "Water environment",
        "Resource field and two agents",
    ]
    choice, ok = W.QInputDialog.getItem(
        home, "Build an experiment", "Start from", options, 0, False
    )
    if not ok:
        return
    if choice == options[0]:
        path, _ = W.QFileDialog.getOpenFileName(
            home, "Open study YAML or water JSON", "", "Study (*.yaml *.yml *.json)"
        )
    elif choice == options[-1]:
        path = water_folder(home.library.binary) / "field-recipe.json"
    elif choice == options[-2]:
        path = water_folder(home.library.binary) / "recipe.json"
    else:
        path = (
            BUNDLE / ("boundary", "pulse", "competition")[options.index(choice) - 1] / "study.yaml"
        )
    if not path:
        return
    file = Path(path)
    require(file.stat().st_size <= MIB, "Draft exceeds 1 MiB")
    draft = Draft(home.library.binary, file.read_bytes().decode(), file.suffix == ".json")
    dialog = Builder(home, draft)
    if choice == options[-1]:
        dialog.tabs.setCurrentWidget(dialog.graph)
    dialog.exec()


def pretty(value):
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


class Builder(W.QDialog):
    def __init__(self, home, draft):
        super().__init__(home)
        self.home, self.draft = home, draft
        self.saved = draft.source
        self.setWindowTitle("Studio • Experiment builder")
        self.resize(1040, 690)
        self.setObjectName("builder")
        self.setStyleSheet("""
            #builder { background:#f2f4f1; }
            QTreeWidget, QTableWidget, QPlainTextEdit, QLineEdit {
                background:white; alternate-background-color:#f6f9f8;
                border:1px solid #cedbd6; selection-background-color:#ccece6;
                selection-color:#154940; }
            QTreeWidget::item, QTableWidget::item { padding:4px; }
            QLineEdit { padding:7px; border-radius:5px; }
            QLineEdit:focus { border:2px solid #147564; }
            QHeaderView::section { background:#e2ece9; padding:6px; border:0; }
            QTabBar::tab { padding:9px 14px; background:#e2ece9; }
            QTabBar::tab:selected { background:#09695d; color:white; }
            QTabWidget::pane { border:1px solid #cedbd6; background:white; }
        """)
        shell = dialog_body(self)
        shell.setContentsMargins(22, 20, 22, 20)
        shell.setSpacing(12)
        head = line(shell)
        head.addWidget(label("Experiment builder", "title"))
        head.addStretch()
        self.add = button("Add treatment", lambda: home.guard(self.add_arm))
        head.addWidget(self.add)
        self.undo = button("Undo", self.revert)
        head.addWidget(self.undo)
        head.addWidget(button("Export copy", lambda: home.guard(self.export)))
        self.submit = button("Queue project", lambda: home.guard(self.queue), True)
        head.addWidget(self.submit)
        self.summary = label("", "section", True)
        shell.addWidget(self.summary)
        self.tabs = W.QTabWidget()
        shell.addWidget(self.tabs, 1)
        form = W.QSplitter()
        form.setObjectName("BuilderFields")
        self.tree = W.QTreeWidget()
        self.tree.setHeaderLabels(["Recipe field", "Authored value"])
        self.tree.setColumnWidth(0, 260)
        self.tree.currentItemChanged.connect(self.select)
        form.addWidget(self.tree)
        box = W.QWidget()
        col = W.QVBoxLayout(box)
        col.setContentsMargins(20, 16, 16, 16)
        self.path_label = label("", "section", True)
        col.addWidget(self.path_label)
        self.kind = label("", "muted", True)
        col.addWidget(self.kind)
        self.value = W.QLineEdit()
        self.value.setMaxLength(MIB)
        self.value.textEdited.connect(self.field_pending)
        self.value.setAccessibleName("Field value")
        self.value.returnPressed.connect(lambda: home.guard(self.commit))
        col.addWidget(self.value)
        self.hint = label("", "muted", True)
        col.addWidget(self.hint)
        self.apply = button("Apply field", lambda: home.guard(self.commit), True)
        col.addWidget(self.apply)
        self.context = label("", "", True)
        col.addWidget(self.context)
        col.addStretch()
        col.addWidget(
            label(
                "Apply one change at a time. Queueing captures this revision and leaves execution paused.",
                "muted",
                True,
            )
        )
        form.addWidget(box)
        form.setSizes([590, 380])
        self.tabs.addTab(form, "Fields")
        self.matrix = W.QTableWidget()
        self.matrix.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.matrix.cellActivated.connect(self.activate)
        self.tabs.addTab(self.matrix, "Ports" if draft.water else "Treatments")
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        self.source = W.QPlainTextEdit()
        self.source.setAccessibleName("Authored source")
        self.source.textChanged.connect(self.pending)
        layout.addWidget(self.source)
        row = line(layout)
        row.addStretch()
        self.parse = button("Apply source", self.parse_source, True)
        row.addWidget(self.parse)
        self.tabs.addTab(page, "Source")
        self.diff = W.QPlainTextEdit()
        self.plan = W.QPlainTextEdit()
        for widget, title in [(self.diff, "Changes"), (self.plan, "Dry run")]:
            widget.setReadOnly(True)
            self.tabs.addTab(widget, title)
        self.graph = None
        if draft.water:
            from .process_canvas import Graph

            self.graph = Graph(self)
            self.tabs.addTab(self.graph, "Process graph")
        self.errors = W.QListWidget()
        self.errors.setMaximumHeight(102)
        self.errors.itemClicked.connect(self.focus_error)
        self.errors.itemActivated.connect(self.focus_error)
        shell.addWidget(self.errors)
        self.shortcut = QShortcut(QKeySequence.Undo, self)
        self.shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.shortcut.activated.connect(self.revert)
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)
        self.refresh()

    def field_pending(self):
        self.dirty_field = True
        self.add.setEnabled(False)
        self.submit.setEnabled(False)
        self.summary.setText("Unapplied field   ·   Preview stale")
        self.undo.setEnabled(True)
        self.tree.setEnabled(False)
        self.tabs.tabBar().setEnabled(False)
        self.errors.hide()

    def pending(self):
        self.add.setEnabled(False)
        self.submit.setEnabled(False)
        self.parse.setEnabled(True)
        self.undo.setEnabled(True)
        self.tabs.setTabEnabled(0, False)
        self.tabs.setTabEnabled(1, False)
        if self.graph:
            self.tabs.setTabEnabled(self.tabs.indexOf(self.graph), False)
        self.summary.setText("Unapplied source   ·   Preview stale")
        self.errors.hide()

    def parse_source(self):
        self.draft.replace(self.revision, self.source.toPlainText())
        self.refresh()

    def revert(self):
        if self.parse.isEnabled() or self.dirty_field:
            self.refresh()
        elif self.draft.history:
            self.draft.undo()
            self.refresh()

    def refresh(self, pick=None):
        d = self.draft
        self.revision = d.revision
        self.dirty_field = False
        self.tree.setEnabled(True)
        self.tabs.tabBar().setEnabled(True)
        self.source.blockSignals(True)
        self.source.setPlainText(d.source)
        self.source.blockSignals(False)
        self.parse.setEnabled(False)
        self.undo.setEnabled(bool(d.history))
        self.submit.setEnabled(not d.issues)
        self.add.setVisible(
            not d.issues
            and d.preview["profile"] == "external"
            and d.document["model"].get("adapter_level", 1) == 1
        )
        self.add.setEnabled(not d.issues)
        self.tabs.setTabEnabled(0, d.document is not None)
        self.tabs.setTabEnabled(1, d.document is not None)
        if self.graph:
            self.tabs.setTabEnabled(self.tabs.indexOf(self.graph), d.document is not None)
            self.graph.refresh()
        self.errors.clear()
        for path, message in d.issues:
            item = W.QListWidgetItem(message)
            item.setData(Qt.UserRole, path)
            self.errors.addItem(item)
        self.errors.setVisible(bool(d.issues))
        self.tree.clear()
        self.items = {}
        groups = {}
        self.values = dict(fields(d.document)) if d.document is not None else {}
        if d.water and d.document is not None:
            for name, spec in d.ports.items():
                if not spec["output"]:
                    self.values.setdefault(("links", name), "")
        arms = [k[1] for k in self.values if len(k) == 3 and k[0] == "treatments" and k[2] == "id"]
        params = {pointer(k): v for k, v in self.values.items() if k[:2] == ("model", "parameters")}
        overrides = {
            p[3] for p in self.values if len(p) == 4 and p[0] == "treatments" and p[2] == "set"
        }
        if not d.issues and not d.water and len(overrides) * len(arms) <= 8192:
            for arm in arms:
                for name in sorted(overrides & params.keys()):
                    self.values.setdefault(("treatments", arm, "set", name), params[name])
        for path, value in self.values.items():
            group = path[0]
            if group not in groups:
                groups[group] = W.QTreeWidgetItem(self.tree, [str(group).replace("_", " ").title()])
            title = " / ".join(map(str, path[1:])) or group
            if len(path) == 4 and group == "treatments" and path[2] == "set":
                title = (
                    str(self.values.get(path[:2] + ("id",), path[1]))
                    + "   ·   "
                    + str(path[3]).split("/")[-1]
                )
            item = W.QTreeWidgetItem(groups[group], [title, encode(value)])
            item.setData(0, Qt.UserRole, path)
            self.items[path] = item
        self.matrix.clear()
        self.cells = {}
        rows = []
        if d.water:
            headers = ["Input", "Type", "Unit", "Source"]
            for key, spec in d.ports.items():
                if not spec["output"]:
                    path = ("links", key)
                    self.cells[len(rows), 3] = path
                    rows.append([key, spec["type"], spec["unit"], str(self.values.get(path, ""))])
        else:
            headers = ["Treatment", "Parameter", "Base", "Effective"]
            for path, v in self.values.items():
                if len(path) == 4 and path[0] == "treatments" and path[2] == "set":
                    self.cells[len(rows), 3] = path
                    rows.append(
                        [
                            str(self.values.get(path[:2] + ("id",), path[1])),
                            str(path[-1]),
                            encode(params.get(path[-1])),
                            encode(v),
                        ]
                    )
        self.matrix.setColumnCount(len(headers))
        self.matrix.setHorizontalHeaderLabels(headers)
        self.matrix.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.matrix.setItem(r, c, W.QTableWidgetItem(str(val)))
        self.matrix.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        for group in groups.values():
            group.setExpanded(False)
        self.tree.setAlternatingRowColors(True)
        self.select(None)
        if self.items:
            key = (
                pick
                if pick in self.items
                else next(iter(self.cells.values()), next(iter(self.items)))
            )
            self.items[key].parent().setExpanded(True)
            self.tree.setCurrentItem(self.items[key])
        if d.document is None:
            self.tabs.setCurrentIndex(2)
        info = d.preview or {}
        status = "Blocked   ·   Preview stale" if d.issues else "Ready"
        count = len(info.get("jobs", []))
        self.summary.setText(
            f"Revision {self.revision}   ·   {status}   ·   {info.get('profile', '—')}   ·   {count} trial{'s' if count != 1 else ''}"
        )
        if info:
            preview = {k: v for k, v in info.items() if k not in ("models", "recipe", "jobs")}
            preview["budget_per_run"] = (
                info.get("recipe", {}).get("execution", {}).get("budget_per_run", {})
            )
            self.plan.setPlainText(pretty(preview) + "\nJobs\n" + pretty(info["jobs"]))
        else:
            self.plan.setPlainText("No valid preview")
        diff = difference(d.original, d.source)
        if d.initial and not d.issues:
            before = {pointer(k): encode(v) for k, v in fields(d.initial)}
            after = {pointer(k): encode(v) for k, v in fields(d.resolved())}
            diff += "\nResolved values\n" + "\n".join(
                f"{k}    {before.get(k, 'absent')} → {after.get(k, 'absent')}"
                for k in sorted(before.keys() | after.keys())
                if before.get(k) != after.get(k)
            )
        self.diff.setPlainText(diff if d.source != d.original else "No changes since import")

    def select(self, item):
        key = item.data(0, Qt.UserRole) if item else None
        self.key = tuple(key) if key else None
        self.apply.setEnabled(bool(key))
        self.value.setEnabled(bool(key))
        self.context.clear()
        self.value.clear()
        self.kind.clear()
        self.hint.clear()
        self.path_label.setText("Select a field")
        if not key:
            return
        old = self.values[self.key]
        self.path_label.setText(pointer(key))
        rule = self.draft.constraints(key)
        typename = {str: "Text", int: "Integer", float: "Number", bool: "Boolean"}.get(
            type(old), "Null"
        )
        self.kind.setText(typename + "   ·   Current value   " + encode(old))
        if "enum" in rule:
            self.hint.setText("Allowed values    " + "   ·   ".join(map(str, rule["enum"])))
        elif "minimum" in rule:
            self.hint.setText(f"Range    {rule['minimum']} to {rule['maximum']}")
        elif "const" in rule:
            self.hint.setText("Required value    " + encode(rule["const"]))
        self.value.setText(old if isinstance(old, str) else encode(old))
        if pointer(key) not in self.draft.locations:
            self.kind.setText("Inherited or missing   ·   Apply to set explicitly")
        if len(key) == 4 and key[0] == "treatments" and key[2] == "set":
            name = self.values.get(self.key[:2] + ("id",), key[1])
            self.path_label.setText(f"Treatment   ·   {name}")
            param = str(key[-1])
            base = next((v for k, v in self.values.items() if pointer(k) == param), None)
            self.context.setText(
                f"{param}\n\nBase value    {encode(base)}\nEffective value    {encode(old)}"
            )
        if key[0] == "links" and self.draft.water:
            spec = self.draft.ports.get(key[-1], {})
            choices = [
                k
                for k, v in self.draft.ports.items()
                if v["output"]
                and all(v[t] == spec.get(t) for t in ("type", "unit"))
                and k.split("/")[0] != key[-1].split("/")[0]
            ]
            self.context.setText("Compatible outputs\n" + "\n".join(choices))

    def activate(self, row, _column):
        self.focus_field(self.cells[row, 3])

    def focus_error(self, item):
        self.focus_field(tuple(item.data(Qt.UserRole)))

    def focus_field(self, key):
        if key in self.items:
            self.tabs.setCurrentIndex(0)
            self.items[key].parent().setExpanded(True)
            self.tree.setCurrentItem(self.items[key])
            self.value.setFocus()
            self.value.selectAll()
        else:
            self.tabs.setCurrentIndex(2)
            self.source.setFocus()

    def commit(self):
        require(not self.parse.isEnabled() and self.key, "Select a parsed field")
        key = self.key
        text = self.value.text()
        value = text if isinstance(self.values[key], str) else json.loads(text)
        self.draft.edit(self.revision, key, value)
        self.refresh(key)

    def add_arm(self):
        params = {pointer(k): v for k, v in self.values.items() if k[:2] == ("model", "parameters")}
        require(params, "No scalar parameters available")
        name, ok = W.QInputDialog.getText(self, "Add treatment", "New treatment ID")
        if not ok:
            return
        key, ok = W.QInputDialog.getItem(self, "Add treatment", "Parameter", list(params), 0, False)
        if not ok:
            return
        old = params[key]
        text, ok = W.QInputDialog.getText(
            self, "Add treatment", key, text=old if isinstance(old, str) else encode(old)
        )
        if ok:
            self.draft.add_arm(
                self.revision, name, key, text if isinstance(old, str) else json.loads(text)
            )
            self.refresh(("treatments", 0, "set", key))

    def export(self):
        require(not self.parse.isEnabled() and not self.dirty_field, "Apply your edits first")
        path, _ = W.QFileDialog.getSaveFileName(
            self,
            "Export to a new file",
            "recipe.json" if self.draft.water else "study.yaml",
            options=W.QFileDialog.DontConfirmOverwrite,
        )
        if path:
            self.draft.export(path)
            self.saved = self.draft.source

    def queue(self):
        require(self.submit.isEnabled(), "Resolve draft errors first")
        engine = None
        if self.draft.preview["profile"] == "external":
            engine, _ = W.QFileDialog.getOpenFileName(self, "Select a trusted simulator")
            if not engine:
                return
        root = self.home.destination("Queue experiment")
        if root:
            self.draft.queue(self.revision, root, engine)
            self.home.open(root)
            self.accept()

    def reject(self):
        dirty = self.parse.isEnabled() or self.dirty_field or self.draft.source != self.saved
        if dirty and (
            W.QMessageBox.question(self, "Discard changes", "Close without exporting this draft?")
            != W.QMessageBox.Yes
        ):
            return
        super().reject()
