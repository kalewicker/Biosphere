"""Immutable Studio specimens and checked Life transfers into fresh visual worlds."""

import json
import struct
import time
import uuid
from dataclasses import dataclass

from .frames import decode
from .plan import digest, encode, require
from .timeline import step
from .visual import Store, World, component, fingerprint

SCHEMA = "biosphere.museum.v1"
RULE = "B3/S23"


def life_frame(w, h, periodic, tick, cells):
    return decode(
        "life", struct.pack("<8sIIIQ", b"BSLIFE01", w, h, int(periodic), tick) + cells, tick, None
    )


def origin(world):
    return {
        "source": world.source,
        "interval": [world.frame.tick, world.frame.tick],
        "checkpoint_sha256": fingerprint(world.frame),
        "history_sha256": digest(world.edits),
        "observer": None,
        "license": "Unspecified · local use",
    }


def capture(world, tracked=()):
    f = world.frame
    if tracked:
        sites = component(f, min(tracked))
        require(sites == set(tracked), "Follow selection changed")
        indices = sorted(y * f.width + x for x, y in sites)
    else:
        indices = [i for i, v in enumerate(f.raw[28:]) if v]
    require(indices, "Select a pattern or populate the empty grid first")
    return {
        "schema": SCHEMA,
        "kind": "life",
        "origin": origin(world),
        "selector": "moore-component-v1" if tracked else "all-live-v1",
        "context": {
            "rule": RULE,
            "width": f.width,
            "height": f.height,
            "periodic": f.periodic,
            "halo": 0,
            "dependencies": [],
            "target": "empty matching grid",
        },
        "world": world.record(),
        "sites": indices,
    }


def photograph(world, png):
    require(
        png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) <= 4 * 1024 * 1024, "Invalid photograph"
    )
    return {
        "schema": SCHEMA,
        "kind": "photograph",
        "origin": origin(world),
        "selector": "viewport-png-v1",
        "png": png.hex(),
    }


def e10():
    """Reuse the pinned E10 design, template detector and independent replay."""
    from science.specimens import study

    runs = study.sources(None)
    bundle = study.preserve(runs, study.analyze_life(runs))
    card = bundle["cards"]["glider"]
    replay = study.restore({"design": bundle["design"], "cards": {"glider": card}}, None)["glider"]
    f = life_frame(study.N, study.N, True, card["interval"][0], replay[0])
    data = capture(
        World(
            f,
            {
                "scene": "E10 glider",
                "design": digest(bundle["design"]),
                "selector": card["selector"],
                "branch": card["branch"],
            },
        )
    )
    require(data["sites"] == sorted(card["sites"][0]), "Incomplete template")
    data["origin"]["interval"] = card["interval"]
    data["selector"] = card["selector"]
    data["reference"] = card["source_sha256"][f.tick :]
    return data


def source(data):
    require(data["schema"] == SCHEMA and data["kind"] == "life", "A photograph cannot be resumed")
    f = World.restore(data["world"]).frame
    require(fingerprint(f) == data["origin"]["checkpoint_sha256"], "Changed source checkpoint")
    return f


def blank(data):
    f = source(data)
    return life_frame(f.width, f.height, f.periodic, 0, bytes(f.width * f.height))


def mapping(data, target, dx, dy):
    f = source(data)
    c = data["context"]
    require(
        c["rule"] == RULE and not c["dependencies"] and c["halo"] == 0,
        "Required rule or context unavailable",
    )
    require(
        target.profile == "life"
        and (target.width, target.height, target.periodic)
        == (f.width, f.height, f.periodic)
        == (c["width"], c["height"], c["periodic"]),
        "Grid dimensions or boundary do not match",
    )
    require(
        not any(target.raw[28:]), "Choose an empty world. Existing cells would change the context."
    )
    require(
        type(dx) is int and type(dy) is int and (f.periodic or (dx, dy) == (0, 0)),
        "Translation requires a periodic boundary",
    )
    sites = data["sites"]
    require(
        sites
        and sorted(set(sites)) == sites
        and all(type(i) is int and 0 <= i < f.width * f.height and f.raw[28 + i] for i in sites),
        "Invalid extract",
    )
    w, h = f.width, f.height
    return [[i, ((i // w + dy) % h) * w + (i % w + dx) % w] for i in sites]


def shifted(f, dx, dy):
    w, h = f.width, f.height
    return bytes(f.raw[28 + ((y - dy) % h) * w + (x - dx) % w] for y in range(h) for x in range(w))


@dataclass(frozen=True)
class Preview:
    card: str
    target: str
    target_sha256: str
    bookmark_sha256: str | None
    dx: int
    dy: int
    sites: list
    intact: list
    restored: list
    differences: list

    def receipt(self):
        return {
            "card": self.card,
            "target": self.target,
            "target_sha256": self.target_sha256,
            "bookmark_sha256": self.bookmark_sha256,
            "shift": [self.dx, self.dy],
            "row_major_mapping": self.sites,
            "source_ticks": [f.tick for f in self.intact],
            "target_ticks": [f.tick for f in self.restored],
            "intact_sha256": [fingerprint(f) for f in self.intact],
            "restored_sha256": [fingerprint(f) for f in self.restored],
            "different_cells": self.differences,
        }


def compare(key, data, name, target, dx, dy, bookmark=None):
    sites = mapping(data, target, dx, dy)
    cells = bytearray(target.raw[28:])
    for _, j in sites:
        cells[j] = 1
    restored = [decode("life", target.raw[:28] + cells, target.tick, None)]
    intact = [source(data)]
    for _ in range(12):
        intact.append(step(intact[-1]))
        restored.append(step(restored[-1]))
    if "reference" in data:
        from science.specimens.worlds import digest as raw_digest

        require(
            [raw_digest(f.raw[28:]) for f in intact] == data["reference"], "E10 trajectory mismatch"
        )
    differences = [
        sum(x != y for x, y in zip(shifted(a, dx, dy), b.raw[28:], strict=True))
        for a, b in zip(intact, restored, strict=True)
    ]
    return Preview(
        key, name, fingerprint(target), bookmark, dx, dy, sites, intact, restored, differences
    )


class Museum:
    def __init__(self, library):
        self.store = Store(library)
        self.library = library
        with library.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS specimen_data(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS specimens(id TEXT PRIMARY KEY, metadata TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS transfers(id TEXT PRIMARY KEY, specimen TEXT, receipt TEXT NOT NULL);
            """)

    def add(self, name, data, parent=None):
        require(0 < len(name.strip()) <= 100, "Enter a name up to 100 characters")
        ref = digest(data)
        meta = {
            "name": name.strip(),
            "data": ref,
            "parent": parent,
            "created_ns": time.time_ns(),
            "kind": data["kind"],
            "selector": data["selector"],
            "origin": data["origin"],
        }
        key = digest(meta)
        with self.library.db() as db:
            db.execute("INSERT OR IGNORE INTO specimen_data VALUES(?,?)", (ref, encode(data)))
            db.execute("INSERT INTO specimens VALUES(?,?)", (key, encode(meta)))
        return key

    def entries(self):
        with self.library.db() as db:
            rows = db.execute("SELECT id,metadata FROM specimens ORDER BY rowid DESC").fetchall()
        for key, raw in rows:
            meta = json.loads(raw)
            require(digest(meta) == key, "Changed specimen metadata")
            yield key, meta

    def get(self, key):
        with self.library.db() as db:
            row = db.execute("SELECT metadata FROM specimens WHERE id=?", (key,)).fetchone()
            require(row, "Specimen unavailable")
            meta = json.loads(row[0])
            require(digest(meta) == key, "Changed specimen metadata")
            payload = db.execute(
                "SELECT payload FROM specimen_data WHERE id=?", (meta["data"],)
            ).fetchone()
        require(payload, "Specimen data unavailable")
        data = json.loads(payload[0])
        require(digest(data) == meta["data"] and data["schema"] == SCHEMA, "Corrupt specimen data")
        return data

    def clone(self, key, name):
        return self.add(name, self.get(key), parent=key)

    def record(self, key, status, details):
        item = {
            "id": uuid.uuid4().hex,
            "specimen": key,
            "time_ns": time.time_ns(),
            "status": status,
            "details": details,
        }
        with self.library.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if status == "restored" and details["target"]:
                row = db.execute(
                    "SELECT checksum FROM visual_marks WHERE id=?", (details["target"],)
                ).fetchone()
                if not row or row[0] != details["bookmark_sha256"]:
                    item.update(
                        status="rejected",
                        details={"target": details["target"], "reason": "Preview changed"},
                    )
            ref = digest(item)
            db.execute("INSERT INTO transfers VALUES(?,?,?)", (ref, key, encode(item)))
        require(item["status"] == status, "Preview changed. Check the target again.")
        return ref

    def history(self, key):
        with self.library.db() as db:
            rows = db.execute(
                "SELECT id,receipt FROM transfers WHERE specimen=? ORDER BY rowid DESC", (key,)
            ).fetchall()
        for ref, raw in rows:
            item = json.loads(raw)
            require(digest(item) == ref and item["specimen"] == key, "Corrupt transfer evidence")
            yield item

    def preview(self, key, target="", dx=0, dy=0):
        try:
            data = self.get(key)
            if target:
                world, _, checksum = self.store.snapshot(target)
                frame = world.frame
            else:
                frame, checksum = blank(data), None
            return compare(key, data, target, frame, dx, dy, checksum)
        except (ValueError, KeyError, TypeError) as exc:
            self.record(key, "rejected", {"target": target, "shift": [dx, dy], "reason": str(exc)})
            raise

    def confirm(self, preview):
        fresh = self.preview(preview.card, preview.target, preview.dx, preview.dy)
        if preview.receipt() != fresh.receipt():
            self.record(
                preview.card, "rejected", {"target": preview.target, "reason": "Preview changed"}
            )
            raise ValueError("Preview changed. Check the new target before confirming.")
        ref = self.record(preview.card, "restored", fresh.receipt())
        return World(fresh.restored[0], {"specimen": fresh.card, "transfer": ref})
