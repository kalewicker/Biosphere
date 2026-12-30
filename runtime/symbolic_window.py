"""Bounded before/after inspection of committed occurrence rewrites."""

from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from . import symbolic
from .plan import encode, require
from .studio import ERRORS
from .studio_window import button, label, line


class Occurrences(W.QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Term", "Node ID", "Path"])
        self.header().setSectionResizeMode(0, W.QHeaderView.Stretch)
        self.itemExpanded.connect(self.expand_term)
        self.count = 0

    def add(self, parent, index, path):
        symbol, *children = self.nodes[index]
        item = W.QTreeWidgetItem(parent, [symbol, str(index), ".".join(map(str, path)) or "root"])
        item.setData(0, Qt.UserRole, [index, path])
        self.count += 1
        if children:
            item.setChildIndicatorPolicy(W.QTreeWidgetItem.ShowIndicator)
        return item

    def expand_term(self, item):
        if item.childCount():
            return
        index, path = item.data(0, Qt.UserRole)
        children = self.nodes[index][1:]
        if self.count + len(children) > 1024:
            item.setExpanded(False)
            self.headerItem().setText(0, "Term · row limit")
            return
        for i, child in enumerate(children):
            self.add(item, child, [*path, i])

    def render(self, nodes, root, path):
        self.clear()
        self.headerItem().setText(0, "Term")
        self.count = 0
        self.nodes = nodes
        item = self.add(self, root, [])
        for pos in path:
            item.setExpanded(True)
            item = item.child(pos)
        item.setExpanded(True)
        item.setBackground(0, QColor("#ffe0ad"))
        self.scrollToItem(item)


class Terms(W.QWidget):
    def __init__(self, binary):
        super().__init__()
        self.report = None
        self.example = binary.parent / "share/biosphere/examples/symbolic.json"
        layout = W.QVBoxLayout(self)
        head = line(layout)
        head.addWidget(button("Run model", self.choose, True))
        head.addWidget(button("Verify attempt", self.verify))
        head.addWidget(button("Run example", lambda: self.load(self.example)))
        head.addStretch()
        head.addWidget(label("Reduction"))
        self.step = W.QSpinBox()
        self.step.setEnabled(False)
        self.step.valueChanged.connect(self.render)
        head.addWidget(self.step)
        self.status = label(
            "Choose a symbolic model or a project attempt folder containing input and result/report.json.",
            "muted",
            True,
        )
        layout.addWidget(self.status)
        self.info = label("", "section", True)
        layout.addWidget(self.info)
        panes = line(layout)
        self.trees = []
        for title in ("Before", "After"):
            col = W.QVBoxLayout()
            panes.addLayout(col, 1)
            col.addWidget(label(title, "tag"))
            tree = Occurrences()
            col.addWidget(tree)
            self.trees.append(tree)
        layout.setStretchFactor(panes, 1)
        layout.addWidget(
            label(
                "Orange marks the selected occurrence. Equal node IDs share storage. Paths use zero-based child indices. Each pane allows 1,024 rows.",
                "muted",
                True,
            )
        )

    def choose(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "Symbolic model", "", "Model (*.json)")
        if path:
            self.load(Path(path))

    def verify(self):
        path = W.QFileDialog.getExistingDirectory(self, "Symbolic attempt")
        if path:
            self.load(Path(path) / "input", Path(path) / "result/report.json")

    def load(self, source, check=None):
        self.report = None
        self.step.setEnabled(False)
        self.info.clear()
        for tree in self.trees:
            tree.clear()
        try:
            r = symbolic.run(source)
            if check:
                require(encode(symbolic.load(check)) == encode(r), "Symbolic replay mismatch")
            self.report = r
            self.step.setRange(int(bool(r["trace"])), r["reductions"])
            self.step.setValue(self.step.minimum())
            self.step.setEnabled(bool(r["trace"]))
            prefix = "Replay verified" if check else "CPU"
            self.status.setText(
                f"{prefix} · {r['reason']} · {r['reductions']} reductions · {r['work']} work · {r['occurrences']} final occurrences · {len(r['state']['nodes'])} stored nodes"
            )
            self.render()
        except ERRORS as exc:
            self.status.setText(str(exc))

    def render(self):
        r = self.report
        if not r:
            return
        nodes = r["state"]["nodes"]
        if r["trace"]:
            event = r["trace"][self.step.value() - 1]
            self.info.setText(
                f"{event['rule']}   ·   Path {event['path']}   ·   Work {event['work']}"
            )
            for tree, key in zip(self.trees, ("before", "after"), strict=True):
                tree.render(nodes, event[key], event["path"])
        else:
            self.info.setText("No committed rewrite · unchanged root")
            for tree in self.trees:
                tree.render(nodes, r["state"]["root"], [])
