"""Ordered, append-only E07 receipts. Resume consumes the exact committed prefix."""

import fcntl
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


@contextmanager
def open_archive(root, mode):
    if mode == "run":
        root.mkdir(parents=True, exist_ok=False)
    path = root / "archive.sqlite"
    flags = {"run": "rwc", "resume": "rw", "verify": "ro"}
    lock = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(lock, (fcntl.LOCK_SH if mode == "verify" else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=" + flags[mode], uri=True)
        ) as db:
            if mode == "run":
                db.execute(
                    "CREATE TABLE events(seq INTEGER PRIMARY KEY, kind TEXT, payload TEXT, chain TEXT)"
                )
            archive = Archive(db, mode == "verify")
            if mode != "run" and not archive.length:
                raise ValueError("missing committed plan")
            if (
                mode == "resume"
                and (root / "report.json").exists()
                and db.execute("SELECT kind FROM events ORDER BY seq DESC LIMIT 1").fetchone()
                != ("report",)
            ):
                raise ValueError("truncated completed archive")
            yield archive
    finally:
        os.close(lock)


class Archive:
    def __init__(self, db, readonly):
        self.db = db
        self.readonly = readonly
        self.length = self.db.execute("SELECT count(*) FROM events").fetchone()[0]
        self.position = 0
        self.chain = ""

    def peek(self):
        if self.position == self.length:
            return None
        row = self.db.execute(
            "SELECT payload FROM events WHERE seq=?", (self.position + 1,)
        ).fetchone()
        if not row:
            raise ValueError("missing event")
        return json.loads(row[0])

    def record(self, kind, payload):
        self.position += 1
        self.chain = digest([self.chain, self.position, kind, payload])
        row = (self.position, kind, encode(payload), self.chain)
        if self.position <= self.length:
            if (
                self.db.execute("SELECT * FROM events WHERE seq=?", (self.position,)).fetchone()
                != row
            ):
                raise ValueError(f"invalid {kind} receipt at {self.position}")
        elif self.readonly:
            raise ValueError(f"missing {kind} receipt")
        else:
            with self.db:
                self.db.execute("INSERT INTO events VALUES(?,?,?,?)", row)
            self.length += 1
