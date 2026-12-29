"""Deterministic Life editing in integer world coordinates, independent of Qt."""

import copy
import hashlib
import itertools
import tempfile
from pathlib import Path

from .frames import decode
from .plan import digest, encode, require

TOOLS = ("rectangle", "lasso", "paint", "erase", "copy", "paste", "move")


def line(a, b):
    x, y = a
    dx, dy = abs(b[0] - x), -abs(b[1] - y)
    sx, sy = (1 if x < b[0] else -1), (1 if y < b[1] else -1)
    error = dx + dy
    while True:
        yield x, y
        if (x, y) == tuple(b):
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x += sx
        if twice <= dx:
            error += dx
            y += sy


def footprint(tool, points, radius):
    require(points, "Empty stroke")
    if tool in ("rectangle", "lasso"):
        require(tool != "lasso" or len(points) >= 3, "Trace a closed area")
        xs, ys = zip(*points, strict=True)
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        require((right - left + 1) * (bottom - top + 1) <= 65536, "Selection too large")
        if tool == "rectangle":
            return {(x, y) for y in range(top, bottom + 1) for x in range(left, right + 1)}
        # Even-odd fill at integer cell centers. Include the rasterized perimeter.
        result = set()
        crossings = {}
        work = 0
        for a, b in zip(points, [*points[1:], points[0]], strict=True):
            work += max(abs(a[0] - b[0]), abs(a[1] - b[1]))
            require(work <= 65536, "Lasso perimeter too long")
            result.update(line(a, b))
            if a[1] > b[1]:
                a, b = b, a
            for y in range(a[1], b[1]):
                x = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                crossings.setdefault(y, []).append(x)
        for y, row in crossings.items():
            row.sort()
            for lo, hi in zip(row[::2], row[1::2], strict=True):
                result.update((x, y) for x in range(int(lo // 1) + 1, int(-(-hi // 1))))
        return result
    centers = {tuple(points[0])}
    work = 0
    for a, b in itertools.pairwise(points):
        work += max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        require(work <= 65536, "Stroke too long")
        centers.update(line(a, b))
    require(
        len(centers) * (2 * radius + 1) ** 2 <= 262144, "Reduce the brush radius or stroke length"
    )
    disk = [
        (x, y)
        for x in range(-radius, radius + 1)
        for y in range(-radius, radius + 1)
        if x * x + y * y <= radius * radius
    ]
    return {(x + dx, y + dy) for x, y in centers for dx, dy in disk}


class Draft:
    def __init__(self, frame):
        require(frame.profile == "life", "Expected a Life grid")
        self.frame = frame
        self.events = []
        self.changes = {}
        self.selection = set()
        self.clipboard = {}
        self.mask = set()
        self.clipped = 0
        self.collisions = 0

    def value(self, i):
        return self.changes.get(i, self.frame.raw[28 + i])

    def image(self):
        raw = bytearray(self.frame.raw)
        for i, value in self.changes.items():
            raw[28 + i] = value
        return decode("life", bytes(raw), self.frame.tick, 0)

    def stamp(self):
        require(self.selection, "Select cells first")
        w = self.frame.width
        left = min(i % w for i in self.selection)
        top = min(i // w for i in self.selection)
        return {(i % w - left, i // w - top): self.value(i) for i in self.selection}

    def preview(self, tool, points=(), radius=0, add=False):
        require(tool in TOOLS and len(self.events) < 128, "Invalid tool or gesture limit reached")
        require(
            type(radius) is int and 0 <= radius <= 32 and type(add) is bool, "Invalid brush options"
        )
        require(
            len(points) <= 2048
            and all(
                len(p) == 2 and all(type(v) is int and abs(v) <= 2**26 for v in p) for p in points
            ),
            "Invalid or excessive stroke points",
        )
        points = [list(p) for p in points]
        result = copy.copy(self)
        result.clipped = result.collisions = 0
        w, h = self.frame.width, self.frame.height

        def project(x, y):
            if not self.frame.periodic and not (0 <= x < w and 0 <= y < h):
                result.clipped += 1
                return None
            return (y % h) * w + x % w

        if tool == "copy":
            require(not points, "Copy takes the current selection")
            result.clipboard = self.stamp()
            values = {i: self.value(i) for i in self.selection}
        elif tool in ("paste", "move"):
            require(len(points) == 1, "Choose a destination")
            stamp = self.clipboard if tool == "paste" else self.stamp()
            require(stamp, "Copy a selection first")
            x, y = points[0]
            # Snapshot before clearing, including dead cells. Overlap is simultaneous.
            dest = {
                i: v for (dx, dy), v in stamp.items() if (i := project(x + dx, y + dy)) is not None
            }
            require(tool != "move" or not result.clipped, "Move would discard cells at the wall")
            values = dict.fromkeys(self.selection, 0) if tool == "move" else {}
            result.collisions = sum(self.value(i) for i in dest if i not in values)
            values.update(dest)
            result.selection = set(dest)
        else:
            mask = {
                i for x, y in footprint(tool, points, radius) if (i := project(x, y)) is not None
            }
            if tool in ("rectangle", "lasso"):
                result.selection = mask | self.selection if add else mask
                values = {i: self.value(i) for i in result.selection}
            else:
                values = dict.fromkeys(mask, int(tool == "paint"))
        require(0 < len(values) <= 4096, "No sites inside grid or more than 4096 sites")
        indices = sorted(values)
        writes = [[i, self.value(i), values[i]] for i in indices]
        require(
            sum(len(e["writes"]) for e in self.events) + len(writes) <= 16384,
            "Draft write limit reached",
        )
        event = {
            "tool": tool,
            "points": points,
            "radius": radius,
            "add": add,
            "clipped": result.clipped,
            "mask_sha256": digest(indices),
            "writes": writes,
        }
        result.events = [*self.events, event]
        result.mask = set(indices)
        result.changes = self.changes.copy()
        for i, _, value in writes:
            if value == self.frame.raw[28 + i]:
                result.changes.pop(i, None)
            else:
                result.changes[i] = value
        require(
            len(result.changes) <= 4096 and len(encode(result.events)) <= 510 * 1024,
            "Draft exceeds fork limits",
        )
        return result

    @classmethod
    def replay(cls, frame, events):
        draft = cls(frame)
        for event in events:
            draft = draft.preview(event["tool"], event["points"], event["radius"], event["add"])
            require(encode(draft.events[-1]) == encode(event), "Stroke replay mismatch")
        return draft

    def plan(self, row):
        require(self.changes, "Make a change before creating a fork")
        checkpoint = hashlib.sha256(self.frame.raw).hexdigest()
        require(row["frames"].get(str(self.frame.tick)) == checkpoint, "Stale frame")
        return {
            "version": 2,
            "operation": "set_region",
            "tick": self.frame.tick,
            "treatment": row["treatment"],
            "seed": row["seed"],
            "checkpoint_sha256": checkpoint,
            "periodic": self.frame.periodic,
            "events": self.events,
            "events_sha256": digest(self.events),
            "brush": {
                "version": 1,
                "quantization": "floor",
                "interpolation": "bresenham",
                "radius_unit": "cell",
                "collision": "replace",
                "rng": "none",
            },
            "post_sha256": hashlib.sha256(self.image().raw).hexdigest(),
        }


def checkpoint(project, row, tick):
    require(row["profile"] == "life" and row["sealed"], "Select a completed Life checkpoint")
    task = project.inspect(row["task"])
    require(
        task["state"] == "completed"
        and task["kind"] != "fork"
        and task["attempts"][-1]["id"] == row["attempt"],
        "Choose an unedited completed parent",
    )
    report = task["attempts"][-1]["report"]
    require(
        any(
            r["run_id"] == row["run"]
            and r["treatment"] == row["treatment"]
            and r["seed"] == row["seed"]
            for r in report["runs"]
        )
        and any(
            a["run_id"] == row["run"]
            and a["attempt_id"] == row["worker"]
            and a["state"] == "completed"
            for a in report["attempts"]
        ),
        "Parent worker identity changed",
    )
    trace = next((t for t in report["life"] if t["run_id"] == row["run"]), None)
    require(
        trace and tick in trace["checkpoints"] and tick < trace["start"] + len(trace["counts"]) - 1,
        "Choose a retained checkpoint before the final tick",
    )
    require(row["frames"][str(tick)] == trace["sha256"][str(tick)], "Frame changed")
    return task


def submit(project, row, draft):
    checkpoint(project, row, draft.frame.tick)
    plan = draft.plan(row)
    require(Draft.replay(draft.frame, plan["events"]).plan(row) == plan, "Invalid draft")
    batch = "region-" + digest([row["attempt"], plan])[:20]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "region.json").write_text(encode(plan))
        manifest = folder / "project.json"
        manifest.write_text(
            encode(
                {
                    "version": 1,
                    "name": batch,
                    "limits": project.status()["limits"],
                    "tasks": [
                        {"id": "fork", "kind": "fork", "source": row["task"], "plan": "region.json"}
                    ],
                }
            )
        )
        project.submit(manifest)
    return batch + "/fork"
