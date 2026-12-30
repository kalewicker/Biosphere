"""Client-only layout and keyboard navigation for Studio workspaces."""

import json

from PySide6 import QtWidgets as W
from PySide6.QtCore import QEvent, QIODevice, QObject, QRect, QSaveFile, Qt, QTimer
from PySide6.QtGui import QAction


def screens():
    return [s.availableGeometry() for s in W.QApplication.screens()]


def fit(rect, areas):
    # Coordinates are logical pixels. Prefer the monitor with the largest overlap.
    def overlap(area):
        part = rect.intersected(area)
        return part.width() * part.height()

    area = max(areas, key=overlap).adjusted(8, 32, -8, -8)
    w, h = min(rect.width(), area.width()), min(rect.height(), area.height())
    return QRect(
        max(area.x(), min(rect.x(), area.right() - w + 1)),
        max(area.y(), min(rect.y(), area.bottom() - h + 1)),
        w,
        h,
    )


class FocusArea(W.QScrollArea):
    def __init__(self):
        super().__init__()
        W.QApplication.instance().focusChanged.connect(self.reveal)
        W.QApplication.instance().screenRemoved.connect(self.remap)

    def remap(self):
        if isinstance(self.window(), W.QDialog):
            QTimer.singleShot(0, self, self.recover)

    def recover(self):
        window = self.window()
        if screens():
            window.setGeometry(fit(window.geometry(), screens()))

    def reveal(self):
        target = W.QApplication.focusWidget()
        if target and self.isAncestorOf(target) and target.window() == self.window():
            self.ensureWidgetVisible(target, 12, 12)

    def eventFilter(self, obj, event):
        result = super().eventFilter(obj, event)
        if event.type() in (QEvent.LayoutRequest, QEvent.Resize, QEvent.Show):
            QTimer.singleShot(0, self, self.reveal)
        return result

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reveal()


def scroll(content):
    area = FocusArea()
    area.setFrameShape(W.QFrame.NoFrame)
    area.setWidgetResizable(True)
    area.setWidget(content)
    area.setFocusPolicy(Qt.NoFocus)
    return area


def dialog_body(dialog):
    body = W.QWidget()
    outer = W.QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.addWidget(scroll(body))
    dialog.setGeometry(fit(dialog.geometry(), screens()))
    return W.QVBoxLayout(body)


class WorkspaceLayout(QObject):
    def __init__(self, window, name, panel, title):
        super().__init__(window)
        self.window = window
        self.path = window.library.path.with_name(f"{name}-layout.json")
        self.initial = window.size()
        self.title = title
        self.tabs = W.QTabWidget()
        self.tabs.installEventFilter(self)
        self.tabs.setAccessibleName("Workspace panels")
        self.tabs.addTab(scroll(window.takeCentralWidget()), name.title())
        window.setCentralWidget(self.tabs)
        self.side = scroll(panel)
        self.dock = W.QDockWidget(title, window)
        self.dock.setObjectName(name + "-panel")
        self.dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.dock.setFeatures(W.QDockWidget.DockWidgetMovable | W.QDockWidget.DockWidgetFloatable)
        self.dock.setWidget(self.side)
        window.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.menu = W.QToolButton()
        self.menu.setText("Layout")
        self.menu.setFocusPolicy(Qt.StrongFocus)
        self.menu.setPopupMode(W.QToolButton.InstantPopup)
        menu = W.QMenu(self.menu)
        self.menu.setMenu(menu)
        window.statusBar().addPermanentWidget(self.menu)
        for key, label, shortcut, fn in [
            ("panel", "Switch panel", "F6", self.switch),
            ("float", "Undock or dock panel", "Ctrl+Shift+U", self.toggle),
            ("save", "Save layout", "Ctrl+Shift+S", self.save),
            ("reset", "Reset layout", "Ctrl+Shift+0", self.reset),
            ("restore", "Restore layout", "Ctrl+Shift+R", self.restore),
        ]:
            action = QAction(label, window)
            action.setObjectName("layout." + key)
            action.setShortcut(shortcut)
            action.triggered.connect(fn)
            window.addAction(action)
            menu.addAction(action)
        self.dock.topLevelChanged.connect(self.changed)
        window.installEventFilter(self)
        app = W.QApplication.instance()
        app.screenRemoved.connect(self.recover)
        app.screenAdded.connect(self.watch)
        for screen in app.screens():
            self.watch(screen)
        if self.path.exists():
            self.restore()
        else:
            self.reset()

    def watch(self, screen):
        screen.availableGeometryChanged.connect(self.recover)

    def recover(self):
        QTimer.singleShot(0, self, self.clamp)

    def clamp(self):
        areas = screens()
        if areas:
            for widget in [self.window, self.dock] if self.dock.isFloating() else [self.window]:
                widget.setGeometry(fit(widget.geometry(), areas))
            self.changed()

    def eventFilter(self, obj, event):
        if obj == self.tabs:
            if event.type() == QEvent.Resize and hasattr(self.window, "arrange"):
                self.window.arrange(self.tabs.width())
        elif event.type() in (QEvent.Resize, QEvent.Show):
            self.changed()
        return False

    def changed(self):
        compact = self.window.width() < 1024 and not self.dock.isFloating()
        if compact and self.tabs.count() == 1:
            self.dock.hide()
            self.dock.setWidget(None)
            self.tabs.addTab(self.side, self.title)
        elif not compact and self.tabs.count() == 2:
            self.tabs.removeTab(1)
            self.dock.setWidget(self.side)
            self.side.show()
            self.dock.show()
        self.tabs.tabBar().setVisible(compact)

    def switch(self):
        center = self.tabs.widget(0)
        side = self.side.isAncestorOf(W.QApplication.focusWidget()) or self.tabs.currentIndex() == 1
        if self.tabs.count() == 2:
            self.tabs.setCurrentIndex(0 if side else 1)
        area = center if side else self.side
        area.window().activateWindow()
        for widget in area.findChildren(W.QWidget):
            if widget.isVisible() and widget.isEnabled() and widget.focusPolicy() & Qt.TabFocus:
                widget.setFocus(Qt.ShortcutFocusReason)
                break

    def floating(self, value):
        if self.tabs.count() == 2 and value:
            self.tabs.removeTab(1)
            self.dock.setWidget(self.side)
            self.side.show()
        self.dock.setFloating(value)
        self.changed()
        if value:
            self.dock.show()

    def toggle(self):
        self.floating(not self.dock.isFloating())
        self.clamp()

    def save(self):
        state = {
            "version": 1,
            "window": self.window.normalGeometry().getRect(),
            "panel": self.dock.geometry().getRect(),
            "floating": self.dock.isFloating(),
            "left": self.window.dockWidgetArea(self.dock) == Qt.LeftDockWidgetArea,
        }
        data = json.dumps(state).encode()
        file = QSaveFile(str(self.path))
        ok = file.open(QIODevice.WriteOnly) and file.write(data) == len(data) and file.commit()
        self.window.statusBar().showMessage("Layout saved" if ok else file.errorString(), 5000)

    def apply(self, rect, panel, floating, left):
        self.window.setGeometry(fit(rect, screens()))
        self.window.addDockWidget(
            Qt.LeftDockWidgetArea if left else Qt.RightDockWidgetArea, self.dock
        )
        self.floating(floating)
        if floating:
            self.dock.setGeometry(fit(panel, screens()))
        elif self.tabs.count() == 1:
            self.window.resizeDocks([self.dock], [panel.width()], Qt.Horizontal)

    def reset(self):
        rect = QRect(self.window.pos(), self.initial)
        rect.moveCenter(self.window.screen().availableGeometry().center())
        self.apply(rect, QRect(0, 0, 320, 500), False, False)

    def restore(self):
        try:
            state = json.loads(self.path.read_text())
            if state["version"] != 1 or any(
                type(state[k]) is not bool for k in ("left", "floating")
            ):
                raise ValueError
            rects = []
            for key in ("window", "panel"):
                values = state[key]
                if (
                    not isinstance(values, list)
                    or len(values) != 4
                    or any(type(v) is not int or abs(v) > 1000000 for v in values)
                    or min(values[2:]) <= 0
                ):
                    raise ValueError
                rects.append(QRect(*values))
            self.apply(*rects, state["floating"], state["left"])
        except (KeyError, ValueError, TypeError, OSError):
            self.reset()
            self.window.statusBar().showMessage("Layout unavailable. Using defaults.", 5000)
