"""One durable transaction per diagnostic clock. The source attempt stays immutable."""

import fcntl
import json
import os
import sqlite3
from contextlib import closing, contextmanager

from .plan import MIB, digest, encode, integer, require

FORMAT = "biosphere.events.v1"
MAX_BYTES = 128 * MIB


def initialize(db, plan):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA synchronous=FULL")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS recording(id INTEGER PRIMARY KEY CHECK(id=1), plan TEXT NOT NULL,status TEXT NOT NULL,head TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS segments(tick INTEGER PRIMARY KEY,checkpoint TEXT, body TEXT NOT NULL,sha256 TEXT NOT NULL)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS checkpoint_index ON segments(checkpoint)")
        db.execute(
            "INSERT OR IGNORE INTO recording VALUES(1,?,'interrupted',?)",
            (encode(plan), digest(plan)),
        )


def inspect(db, at=None):
    row = db.execute("SELECT plan,status,head FROM recording WHERE id=1").fetchone()
    require(row is not None, "missing event header")
    raw, status, head = row
    plan = json.loads(raw)
    require(plan["format"] == FORMAT and encode(plan) == raw, "invalid event format")
    start = integer(plan["start"], 0, 256)
    stop = integer(plan["through"], start, 256)
    previous = digest(plan)
    tick = start - 1
    size = count = 0
    index = []
    requested = None
    for t, checkpoint, body, seal in db.execute(
        "SELECT tick,checkpoint,body,sha256 FROM segments ORDER BY tick"
    ):
        size += len(body.encode())
        require(size <= MAX_BYTES and t == tick + 1 and t <= stop, "unexpected segment range")
        segment = json.loads(body)
        require(
            segment["tick"] == t
            and segment["previous"] == previous
            and segment["checkpoint"] == checkpoint == plan["checkpoints"].get(str(t))
            and encode(segment) == body
            and digest(segment) == seal,
            "invalid event segment",
        )
        count += len(segment["events"])
        index.append(
            {"tick": t, "checkpoint": checkpoint, "sha256": seal, "events": len(segment["events"])}
        )
        if at == t:
            requested = segment
        previous, tick = seal, t
    require(
        status in ("interrupted", "truncated", "complete")
        and head == previous
        and (status == "complete") == (tick == stop),
        "invalid recording head",
    )
    require(at is None or requested is not None, "tick outside committed recording")
    return {
        "plan": plan,
        "status": status,
        "head": head,
        "last": tick if index else None,
        "payload_bytes": size,
        "events": count,
        "segments": index,
        **({"segment": requested} if at is not None else {}),
    }


@contextmanager
def closing_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def persist(path, plan, layers, budget):
    """Replay and match the whole prefix before allowing any append."""
    integer(budget, 1, MAX_BYTES)
    require(not path.is_symlink(), "unexpected event link")
    with closing_directory(path.parent) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(path)) as db:
            initialize(db, plan)
            saved = inspect(db)
            require(saved["plan"] == plan, "event source changed")
            previous = digest(plan)
            size = 0
            tick = plan["start"] - 1
            for t, layer in layers:
                require(t == tick + 1 and t <= plan["through"], "unexpected event order")
                tick = t
                checkpoint = plan["checkpoints"].get(str(t))
                segment = dict(layer, tick=t, previous=previous, checkpoint=checkpoint)
                body = encode(segment)
                seal = digest(segment)
                size += len(body.encode())
                if saved["last"] is not None and t <= saved["last"]:
                    require(
                        saved["segments"][t - plan["start"]]["sha256"] == seal,
                        "replayed event prefix changed",
                    )
                elif size > budget:
                    with db:
                        db.execute("UPDATE recording SET status='truncated'")
                    break
                else:
                    with db:
                        db.execute(
                            "INSERT INTO segments VALUES(?,?,?,?)", (t, checkpoint, body, seal)
                        )
                        db.execute(
                            "UPDATE recording SET status=?,head=?",
                            ("complete" if t == plan["through"] else "interrupted", seal),
                        )
                previous = seal
            else:
                require(tick == plan["through"], "incomplete event generator")
            return {"path": str(path), **inspect(db)}


@contextmanager
def verified(path, expected=None, at=None):
    """Keep checksum verification and any subsequent scan in one read transaction."""
    require(path.is_file() and not path.is_symlink(), "expected a recording file")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        report = inspect(db, at)
        require(expected is None or report["head"] == expected, "recording digest mismatch")

        def rows():
            for (body,) in db.execute("SELECT body FROM segments ORDER BY tick"):
                yield json.loads(body)

        yield report, rows()


def load(path, at=None, expected=None):
    with verified(path, expected, at) as (report, _):
        return report
