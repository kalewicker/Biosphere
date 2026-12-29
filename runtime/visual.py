"""Private Life exploration. Keep view state and brush history outside project journals."""

import hashlib
import json
import math
import struct
import time
import uuid

from .frames import decode
from .plan import digest, encode, require
from .regions import BRUSH, Draft
from .timeline import step


def glider():
    w, h = 32, 24
    cells = bytearray(w * h)
    for x, y in ((1, 0), (2, 1), (0, 2), (1, 2), (2, 2)):
        cells[(y + 6) * w + x + 9] = 1
    return decode("life", struct.pack("<8sIIIQ", b"BSLIFE01", w, h, 1, 0) + cells, 0, None)


def fingerprint(frame):
    return hashlib.sha256(frame.raw).hexdigest()


def neighbors(frame, site):
    x, y = site
    for u in range(x - 1, x + 2):
        for v in range(y - 1, y + 2):
            if frame.periodic:
                yield u % frame.width, v % frame.height
            elif 0 <= u < frame.width and 0 <= v < frame.height:
                yield u, v


def component(frame, site):
    cell = frame.pick(*site)
    require(cell and cell[2][0], "Choose a live cell to follow")
    result = {cell[:2]}
    todo = list(result)
    while todo:
        for p in neighbors(frame, todo.pop()):
            if p not in result and frame.pick(*p)[2][0]:
                result.add(p)
                todo.append(p)
    return result


def successor(before, after, sites):
    """A camera hint only. Refuse ambiguous splits and merges."""
    candidates = {q for p in sites for q in neighbors(before, p) if after.pick(*q)[2][0]}
    if not candidates:
        return set()
    group = component(after, next(iter(candidates)))
    if not candidates <= group or any(
        q not in sites and before.pick(*q)[2][0] for p in group for q in neighbors(after, p)
    ):
        return set()
    return group


def center(frame, sites):
    anchor = min(sites)

    def mean(axis, n):
        origin = anchor[axis]
        offsets = [p[axis] - origin for p in sites]
        if frame.periodic:
            offsets = [(v + n // 2) % n - n // 2 for v in offsets]
        return (origin + sum(offsets) / len(offsets) + 0.5) % n

    return mean(0, frame.width), mean(1, frame.height)


class World:
    def __init__(self, frame, source):
        require(
            frame.profile == "life" and frame.width * frame.height <= 16384,
            "Visual exploration supports Life grids up to 16,384 cells",
        )
        self.initial = self.frame = frame
        self.source = source
        self.edits = []

    def advance(self):
        self.frame = step(self.frame)

    def edited(self, draft):
        require(
            draft.frame.raw == self.frame.raw and len(draft.events) == 1 and draft.changes,
            "Choose a stroke that changes this frame",
        )
        event = draft.events[0]
        require(event["tool"] in ("paint", "erase"), "Expected a brush stroke")
        result = World(self.initial, self.source)
        result.frame = Draft.replay(self.frame, [event]).image()
        result.edits = [
            *self.edits,
            {
                "tick": self.frame.tick,
                "event": event,
                "before": fingerprint(self.frame),
                "after": fingerprint(result.frame),
            },
        ]
        require(
            len(result.edits) <= 1024 and len(encode(result.edits)) <= 4 * 1024 * 1024,
            "Visual edit history full. Save a bookmark before starting a new session.",
        )
        return result

    def replay(self):
        require(
            (self.frame.tick - self.initial.tick) * self.frame.width * self.frame.height <= 5000000,
            "Replay exceeds five million cell updates",
        )
        frame = self.initial
        for edit in self.edits:
            require(frame.tick <= edit["tick"] <= self.frame.tick, "Invalid edit time")
            while frame.tick < edit["tick"]:
                frame = step(frame)
            require(fingerprint(frame) == edit["before"], "Edit precondition failed")
            frame = Draft.replay(frame, [edit["event"]]).image()
            require(fingerprint(frame) == edit["after"], "Edit replay mismatch")
        while frame.tick < self.frame.tick:
            frame = step(frame)
        require(frame.raw == self.frame.raw, "Visual replay diverged")
        return frame

    def record(self):
        return {
            "schema": "biosphere.visual.life.v1",
            "rule": "B3/S23",
            "observers": [],
            "source": self.source,
            "initial": self.initial.raw.hex(),
            "frame": self.frame.raw.hex(),
            "brush": dict(BRUSH),
            "edits": self.edits,
        }

    @classmethod
    def restore(cls, data):
        def read(value):
            require(
                isinstance(value, str) and 56 <= len(value) <= 2 * (16384 + 28),
                "Invalid visual frame",
            )
            raw = bytes.fromhex(value)
            require(len(raw) >= 28, "Truncated visual frame")
            return decode("life", raw, struct.unpack_from("<Q", raw, 20)[0], None)

        world = cls(read(data["initial"]), data["source"])
        world.frame = read(data["frame"])
        world.edits = data["edits"]
        require(
            world.frame.raw[:20] == world.initial.raw[:20]
            and world.frame.tick >= world.initial.tick
            and world.record() == data,
            "Incompatible visual session",
        )
        return world


def check_layout(layout):
    require(
        all(type(layout[k]) is bool for k in ("hidden", "sidebar"))
        and type(layout["speed"]) is int
        and 1 <= layout["speed"] <= 30
        and 0.2 <= layout["zoom"] <= 128
        and len(layout["pan"]) == 2
        and all(math.isfinite(x) for x in layout["pan"]),
        "Invalid visual layout",
    )


class Store:
    def __init__(self, library):
        self.library = library
        with library.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS visual_marks(
                id TEXT PRIMARY KEY, name TEXT, saved INTEGER, payload TEXT, checksum TEXT)""")

    def entries(self):
        with self.library.db() as db:
            return db.execute("SELECT id,name FROM visual_marks ORDER BY saved DESC").fetchall()

    def save(self, world, layout, name=None):
        check_layout(layout)
        key = uuid.uuid4().hex if name is not None else "latest"
        title = name.strip() if name is not None else "Last session"
        require(0 < len(title) <= 100, "Enter a bookmark name up to 100 characters")
        data = {"world": world.record(), "layout": layout}
        with self.library.db() as db:
            db.execute(
                """INSERT INTO visual_marks VALUES(?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET saved=excluded.saved,payload=excluded.payload,
                        checksum=excluded.checksum WHERE visual_marks.id='latest'""",
                (key, title, time.time_ns(), encode(data), digest([key, title, data])),
            )
        return key

    def load(self, key):
        world, layout, _ = self.snapshot(key)
        return world, layout

    def snapshot(self, key):
        with self.library.db() as db:
            item = db.execute(
                "SELECT name,payload,checksum FROM visual_marks WHERE id=?", (key,)
            ).fetchone()
        require(item, "No saved session")
        title, payload, checksum = item
        data = json.loads(payload)
        require(digest([key, title, data]) == checksum, "Bookmark digest mismatch")
        check_layout(data["layout"])
        return World.restore(data["world"]), data["layout"], checksum
