"""Recorded scientific images and variable-timestamp sequences from a pinned worker."""

import copy
import hashlib
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, Qt

from .frames import EXTENSIONS, read_frame
from .picking import mask_name
from .plan import encode, integer, require
from .studio import ERRORS
from .studio_window import button, label, line
from .viewport import PINS, Viewport, palette

CLOCK = {"life": "tick", "field": "step", "hypergraph": "batch"}


def timeline(ticks, ms):
    integer(ms, 1, 60000)
    require(ticks and len(ticks) <= 4096, "Choose 1–4096 recorded frames")
    result = []
    for i, t in enumerate(ticks):
        require(
            type(t) is int and t >= 0 and (i == 0 or t > ticks[i - 1]), "Invalid recorded timeline"
        )
        gap = [ticks[i - 1] + 1, t] if i and t > ticks[i - 1] + 1 else None
        result.append({"tick": t, "timestamp_ms": (t - ticks[0]) * ms, "gap_before": gap})
    return result


class Capture:
    def __init__(self, lab):
        self.row = copy.deepcopy(lab.row)
        self.root = Path(lab.entry["path"])
        self.project = lab.entry["id"]
        self.profile = self.row["profile"]
        require(self.row["sealed"] and self.profile in EXTENSIONS, "Select a sealed spatial worker")
        self.ticks = sorted(map(int, self.row["frames"]))
        require(self.ticks, "No recorded frames")
        source = lab.canvas
        self.view = Viewport()
        self.view.resize(source.size())
        self.view.zoom = source.zoom
        self.view.pan = QPointF(source.pan)
        self.view.mode = source.mode
        self.view.overlay = source.overlay
        self.positions = {key: QPointF(point) for key, point in source.positions.items()}

    def settings(self):
        v = self.view
        graph = self.profile == "hypergraph"
        return {
            "logical_size": [v.width(), v.height()],
            "zoom": v.zoom,
            "pan": v.pan.toTuple(),
            "mode": v.mode,
            "overlay": mask_name(self.profile, v.mode) if v.overlay else None,
            "layer": {
                "life": "alive",
                "field": ("U", "V")[v.mode] if self.profile == "field" else None,
                "hypergraph": "first to last" if v.mode else "ordered incidence",
            }[self.profile],
            "units": {
                "life": "binary occupancy",
                "field": "concentration",
                "hypergraph": "ordered triples",
            }[self.profile],
            "colors": list(PINS) if graph else palette(self.profile),
            "transform": {
                "life": "binary index",
                "field": "round(255 * clamp(value,0,1))",
                "hypergraph": "pin ordinal",
            }[self.profile],
        }

    def export(self, destination, first, last, ms, cancel=lambda i: False):
        require(
            first in self.ticks and last in self.ticks and first <= last,
            "Select recorded endpoints in order",
        )
        frames = timeline([t for t in self.ticks if first <= t <= last], ms)
        dest = Path(destination)
        require(
            not dest.resolve().is_relative_to(self.root.resolve()),
            "Save the capture outside the source project",
        )
        partial = dest.with_name(dest.name + ".partial")
        require(not dest.exists() and not dest.is_symlink(), "Choose an unused capture name")
        partial.mkdir(mode=0o700)
        self.view.positions.clear()
        data = {
            "schema": "biosphere.capture.v1",
            "project": self.project,
            "source": {
                k: self.row[k]
                for k in (
                    "task",
                    "attempt",
                    "worker",
                    "run",
                    "profile",
                    "seed",
                    "treatment",
                    "stream",
                )
            },
            "clock": CLOCK[self.profile],
            "ms_per_unit": ms,
            "range": [first, last],
            "interpolation": "none",
            "view": self.settings(),
            "frames": [],
        }
        for i, stamp in enumerate(frames):
            if cancel(i):
                return None
            tick = stamp["tick"]
            frame = read_frame(self.root, self.row, tick)
            v = self.view
            v.display(frame)
            if self.profile == "hypergraph":
                v.positions = {
                    key: self.positions.get(key, point) for key, point in v.positions.items()
                }
                stamp["layout"] = [
                    [kind, key, *point.toTuple()]
                    for (kind, key), point in sorted(v.positions.items())
                ]
                stamp["coverage"] = [len(frame.edges), frame.population]
            center, scale = v.geometry_world()
            image = v.grab()
            path = partial / f"{i:06d}.png"
            require(image.save(str(path), "PNG"), "PNG write failed")
            data["frames"].append(
                dict(
                    stamp,
                    file=path.name,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    source_sha256=self.row["frames"][str(tick)],
                    center=center.toTuple(),
                    scale=scale,
                    pixels=[image.width(), image.height()],
                    pixel_ratio=image.devicePixelRatio(),
                )
            )
        if cancel(len(frames)):
            return None
        (partial / "capture.json").write_text(encode(data) + "\n")
        dest.mkdir(mode=0o700)
        try:
            partial.replace(dest)
        except OSError:
            dest.rmdir()
            raise
        return dest


class ExportDialog(W.QDialog):
    def __init__(self, lab):
        super().__init__(lab)
        self.setWindowTitle("Export recorded frames")
        self.capture = Capture(lab)
        layout = W.QVBoxLayout(self)
        layout.addWidget(label("Scientific capture", "section"))
        layout.addWidget(
            label(
                "Choose one frame for an image or a range for a timestamped PNG sequence. Gaps stay unfilled.",
                "muted",
                True,
            )
        )
        row = line(layout)
        self.first, self.last = W.QComboBox(), W.QComboBox()
        for name, box in (("From", self.first), ("Through", self.last)):
            box.setAccessibleName(name)
            row.addWidget(label(name))
            row.addWidget(box)
            for tick in self.capture.ticks:
                box.addItem(str(tick), tick)
            box.setCurrentIndex(lab.slider.value())
        self.ms = W.QSpinBox()
        self.ms.setRange(1, 60000)
        self.ms.setValue(lab.ms.value())
        self.ms.setAccessibleName("Milliseconds per logical unit")
        self.ms.setSuffix(" ms / " + CLOCK[self.capture.profile])
        layout.addWidget(self.ms)
        self.info = label("", "muted", True)
        layout.addWidget(self.info)
        layout.addWidget(button("Export to new folder", self.save, True))

    def save(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "New capture directory", "capture")
        if not path:
            return
        count = self.last.currentIndex() - self.first.currentIndex() + 1
        progress = W.QProgressDialog("Rendering verified frames…", "Cancel", 0, max(1, count), self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setAutoReset(False)
        progress.show()

        def cancel(i):
            progress.setValue(i)
            W.QApplication.processEvents()
            return progress.wasCanceled()

        try:
            saved = self.capture.export(
                path, self.first.currentData(), self.last.currentData(), self.ms.value(), cancel
            )
            self.info.setText(
                f"Saved {saved}" if saved else f"Cancelled. Unfinished frames in {path}.partial"
            )
        except ERRORS as exc:
            self.info.setText(str(exc))
        finally:
            progress.close()
