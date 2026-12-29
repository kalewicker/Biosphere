"""Read-only Life tracks and bounded reconstruction between verified frames."""

import struct
from dataclasses import dataclass

from .frames import decode, read_frame
from .plan import require


def step(frame):
    w, h = frame.width, frame.height
    cells = frame.raw[28:]
    result = bytearray(w * h)
    for i, alive in enumerate(cells):
        y, x = divmod(i, w)
        count = 0
        for v in (y - 1, y, y + 1):
            for u in (x - 1, x, x + 1):
                if (u, v) == (x, y):
                    continue
                if frame.periodic:
                    count += cells[(v % h) * w + u % w]
                elif 0 <= u < w and 0 <= v < h:
                    count += cells[v * w + u]
        result[i] = count == 3 or (alive and count == 2)
    tick = frame.tick + 1
    return decode("life", frame.raw[:20] + struct.pack("<Q", tick) + result, tick, None)


@dataclass
class Lane:
    root: str
    row: dict
    trace: dict

    def count(self, tick):
        return self.trace["counts"][tick - self.trace["start"]]

    def recorded(self, tick):
        frame = read_frame(self.root, self.row, tick)
        require(sum(frame.raw[28:]) == self.count(tick), "Grid disagrees with count")
        return frame

    def reconstruct(self, start, target, end):
        frame = self.recorded(start)
        for tick in range(start + 1, end + 1):
            frame = step(frame)
            require(sum(frame.raw[28:]) == self.count(tick), "Replay disagrees with live count")
            if str(tick) in self.row["frames"]:
                require(frame.raw == self.recorded(tick).raw, "Replay disagrees with saved grid")
            if tick == target:
                result = frame
        return result


class Timeline:
    def __init__(self, library, entry, row):
        require(row["profile"] == "life" and row["sealed"], "Choose a completed Life run")
        task = library.project(entry).inspect(row["task"])
        attempts = [a for a in task["attempts"] if a["id"] == row["attempt"]]
        require(len(attempts) == 1 and task["state"] == "completed", "Incomplete attempt")
        self.worker = row["worker"]
        self.source = task.get("source")
        self.fork = attempts[0]["report"].get("fork")
        traces = {t["run_id"]: t for t in attempts[0]["report"]["life"]}
        peers = library.streams(library.refresh(entry), only_attempt=row["attempt"])
        self.lanes = [
            Lane(entry["path"], r, traces[r["run"]])
            for r in peers
            if r["sealed"] and r["seed"] == row["seed"] and r["task"] == row["task"]
        ]
        require(any(l.row["worker"] == row["worker"] for l in self.lanes), "Missing worker")
        expected = {r["run_id"] for r in attempts[0]["report"]["runs"] if r["seed"] == row["seed"]}
        require({l.row["run"] for l in self.lanes} == expected, "Missing matched lanes")
        first = self.lanes[0]
        self.start = first.trace["start"]
        self.stop = self.start + len(first.trace["counts"]) - 1
        self.saved = sorted(map(int, first.row["frames"]))
        self.pins = first.trace["checkpoints"]
        self.anchors = sorted(set(self.saved).intersection(self.pins))
        self.samples = first.trace["frames"]
        require(
            self.stop - self.start < 10000 and 1 <= len(self.lanes) <= 8 and self.saved,
            "Timeline supports up to 10,000 ticks and eight lanes",
        )
        for lane in self.lanes:
            require(
                lane.trace["start"] == self.start
                and len(lane.trace["counts"]) == self.stop - self.start + 1
                and sorted(map(int, lane.row["frames"])) == self.saved
                and lane.row["frames"] == lane.trace["sha256"]
                and lane.trace["checkpoints"] == self.pins
                and lane.trace["frames"] == self.samples,
                "Tracks have incompatible timing",
            )
        self.ticks = range(self.start, self.stop + 1)
        self.count_change = next(
            (t for t in self.ticks if len({lane.count(t) for lane in self.lanes}) > 1), None
        )
        initial = first.recorded(self.saved[0])
        self.size = initial.width * initial.height * len(self.lanes)
        require(self.size * len(self.saved) <= 64 * 1024 * 1024, "Grid comparison exceeds 64 MiB")
        self.grid_change = None
        for tick in self.saved:
            frames = [lane.recorded(tick) for lane in self.lanes]
            require(
                all((f.width, f.height) == (initial.width, initial.height) for f in frames),
                "Grid shape changed",
            )
            if any(f.raw[28:] != frames[0].raw[28:] for f in frames[1:]):
                self.grid_change = tick
                break

    def nearest(self, tick):
        require(tick in self.ticks, "Outside the observation interval")
        return min(self.saved, key=lambda t: abs(tick - t))

    def span(self, tick):
        if tick not in self.ticks or tick in self.saved:
            return None
        start = next((t for t in reversed(self.anchors) if t < tick), None)
        end = next((t for t in self.saved if t > tick), None)
        if start is None or end is None or (end - start) * self.size > 500000:
            return None
        return start, end

    def frames(self, tick, replay=False):
        require(tick in self.ticks, "Outside the observation interval")
        if tick in self.saved:
            return [lane.recorded(tick) for lane in self.lanes]
        if not replay:
            return []
        span = self.span(tick)
        require(span, "No bounded, verifiable replay for this gap")
        return [lane.reconstruct(span[0], tick, span[1]) for lane in self.lanes]
