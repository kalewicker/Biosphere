"""Small transactionally serialized event log. Rebuild the queue from committed events."""

import re
import secrets
import sqlite3
import time
from contextlib import closing

from .protocol import (
    EXPECTED,
    PLAN,
    PROFILE,
    PROFILES,
    assignment,
    digest,
    encode,
    parse,
    require,
    sha,
    validate_output,
    validate_worker,
)


class Queue:
    def __init__(self, config):
        require(config["profile_sha256"] == PROFILE, "changed campaign inputs")
        self.config = config
        self.workers = {}
        self.tasks = {
            (backend, scene): [] for backend in PROFILES[config["profile"]] for scene in EXPECTED
        }
        self.attempts = {}
        self.duplicates = 0
        self.resubmissions = set()
        self.now = 0

    def expire(self, now):
        require(type(now) is int and now >= self.now, "coordinator time regression")
        self.now = now
        for a in self.attempts.values():
            if a["state"] == "leased" and a["deadline"] <= now:
                a["state"] = "expired"

    def offer(self, name, desc):
        require(encode(desc) == encode(self.workers[name]), "unapproved worker or plugin")
        for a in self.attempts.values():
            if a["worker"] == name and a["state"] == "leased":
                return None
        for (backend, scene), ids in self.tasks.items():
            if backend != desc["backend"] or len(ids) >= PLAN["max_attempts"]:
                continue
            if ids and self.attempts[ids[-1]]["state"] in ("leased", "accepted"):
                continue
            lease = assignment(
                self.config["campaign"], self.config["profile"], name, desc, scene, len(ids) + 1
            )
            key = lease["job"]["attempt_id"]
            ids.append(key)
            self.attempts[key] = {
                "worker": name,
                "lease": lease,
                "state": "leased",
                "issued": self.now,
                "deadline": self.now + self.config["ttl_ms"],
                "elapsed_ms": 0,
                "steps": 0,
                "receipt": None,
            }
            return lease
        return None

    def apply(self, name, msg, now, chunks):
        self.expire(now)
        op = msg["op"]
        if op == "enroll":
            require(
                name not in self.workers and re.fullmatch("[a-zA-Z0-9_-]{1,48}", name),
                "invalid or reused name",
            )
            validate_worker(msg["descriptor"], self.config["profile"])
            self.workers[name] = msg["descriptor"]
            return "enrolled"
        require(name in self.workers, "worker not enrolled")
        if op == "pull":
            return self.offer(name, msg["descriptor"])
        a = self.attempts[msg["attempt"]]
        require(a["worker"] == name, "wrong worker")
        if op == "finish" and a["receipt"] is not None:
            require(a["receipt"] == digest(msg), "conflicting duplicate")
            self.duplicates += 1
            self.resubmissions.add(msg["attempt"])
            return "duplicate"
        require(a["state"] in ("leased", "expired"), "closed attempt")
        ms, steps = msg["elapsed_ms"], msg["steps"]
        require(
            type(ms) is int
            and ms >= a["elapsed_ms"]
            and type(steps) is int
            and a["steps"] <= steps <= 48,
            "invalid usage",
        )
        a.update(elapsed_ms=ms, steps=steps)
        if op == "heartbeat":
            if a["state"] == "expired":
                return "expired"
            a["deadline"] = (
                min(self.now, a["issued"] + PLAN["timeout_seconds"] * 1000) + self.config["ttl_ms"]
            )
            return "renewed"
        require(op == "finish", "unknown operation")
        if "error" in msg:
            require(isinstance(msg["error"], str) and msg["error"], "missing failure reason")
            disposition = "failed"
        else:
            validate_output(a["lease"], msg, chunks)
            require(steps == 48, "incomplete usage")
            disposition = "accepted"
        if a["state"] == "expired":
            disposition = "late"
        a.update(
            state=disposition,
            receipt=digest(msg),
            received=self.now,
            error=msg.get("error"),
            device=msg["trace"]["placement"]["device"] if "error" not in msg else None,
        )
        return disposition

    def report(self):
        rows = []
        for (backend, scene), ids in self.tasks.items():
            last = self.attempts[ids[-1]]["state"] if ids else "unstarted"
            state = last
            if last in ("expired", "late", "failed"):
                state = "retryable" if len(ids) < PLAN["max_attempts"] else "exhausted"
            rows.append(
                {
                    "backend": backend,
                    "scene": scene,
                    "state": state,
                    "attempts": ids,
                    "accepted": ids[-1] if state == "accepted" else None,
                }
            )
        attempts = []
        for key, a in self.attempts.items():
            lease = a["lease"]
            attempts.append(
                {
                    "attempt": key,
                    "run": lease["job"]["run_id"],
                    "worker": a["worker"],
                    "generation": lease["generation"],
                    "state": a["state"],
                    "elapsed_ms": a["elapsed_ms"],
                    "steps": a["steps"],
                    "receipt": a["receipt"],
                    "device": a.get("device"),
                    "error": a.get("error"),
                    "issued": a["issued"],
                    "deadline": a["deadline"],
                    "received": a.get("received"),
                }
            )
        recovered = any(
            r["accepted"]
            and len(r["attempts"]) == 2
            and self.attempts[r["attempts"][0]]["state"] == "late"
            and self.attempts[r["attempts"][0]].get("device")
            and self.attempts[r["attempts"][0]]["received"]
            >= self.attempts[r["accepted"]]["received"]
            and r["attempts"][0] in self.resubmissions
            for r in rows
        )
        complete = all(r["accepted"] for r in rows) and all(a["receipt"] for a in attempts)
        return {
            "config": self.config,
            "workers": self.workers,
            "trials": rows,
            "attempts": attempts,
            "complete": complete,
            "recovery_exercised": recovered,
            "mixed_evidence": bool(complete and recovered and self.config["profile"] == "mixed"),
            "accepted": sum(bool(r["accepted"]) for r in rows),
            "duplicates": self.duplicates,
            "reported_steps": sum(a["steps"] for a in attempts),
            "reported_ms": sum(a["elapsed_ms"] for a in attempts),
            "unreconciled": [a["attempt"] for a in attempts if not a["receipt"]],
        }


def initialize(root, profile, ttl):
    require(profile in PROFILES and type(ttl) is int and 2 <= ttl <= 3600, "invalid lease policy")
    config = {
        "campaign": secrets.token_hex(16),
        "profile": profile,
        "ttl_ms": ttl * 1000,
        "profile_sha256": PROFILE,
    }
    root.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(root / "queue.sqlite")) as db, db:
        db.executescript("""
        CREATE TABLE config(data BLOB, tip TEXT);
        CREATE TABLE events(seq INTEGER PRIMARY KEY, stamp INTEGER, worker TEXT, request BLOB, chain TEXT);
        CREATE TABLE chunks(hash TEXT PRIMARY KEY, data BLOB);
        """)
        db.execute("INSERT INTO config VALUES (?,?)", (encode(config), digest(config)))
    return config


def transact(root, name=None, msg=None, *, admin=False):
    path = (root / "queue.sqlite").resolve().as_uri()
    with closing(sqlite3.connect(path + "?mode=rw", uri=True, timeout=15)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        config, tip = db.execute("SELECT data,tip FROM config").fetchone()
        q = Queue(parse(config))
        chunks = dict(db.execute("SELECT hash,data FROM chunks"))
        require(all(sha(raw) == key for key, raw in chunks.items()), "corrupt chunk")
        chain = digest(q.config)
        count = 0
        for seq, t, actor, raw, stored in db.execute("SELECT * FROM events ORDER BY seq"):
            count += 1
            request = parse(raw)
            response = q.apply(actor, request, t, chunks)
            chain = digest([chain, count, t, actor, request, response])
            require(seq == count and chain == stored, "corrupt queue history")
        require(chain == tip, "truncated history")
        now = time.time_ns() // 1_000_000
        q.expire(now)
        if msg is None:
            return dict(q.report(), events=count, chain=chain, chunks=len(chunks))
        require(msg["op"] != "enroll" or admin, "administrative operation")
        require(len(encode(msg)) <= 65536, "oversized request")
        msg = dict(msg)
        if "chunks" in msg:
            require(msg["op"] == "finish" and "error" not in msg, "unexpected frames")
            expected = set(msg["trace"]["sha256"].values())
            require(set(msg["chunks"]) == expected, "missing frames")
            for key, text in msg.pop("chunks").items():
                raw = bytes.fromhex(text)
                require(key == sha(raw), "bad chunk digest")
                db.execute("INSERT OR IGNORE INTO chunks VALUES (?,?)", (key, raw))
                chunks[key] = raw
        response = q.apply(name, msg, now, chunks)
        chain = digest([chain, count + 1, now, name, msg, response])
        db.execute("UPDATE config SET tip=?", (chain,))
        db.execute("INSERT INTO events VALUES (NULL,?,?,?,?)", (now, name, encode(msg), chain))
        return response
