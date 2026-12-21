"""Project journal and local scheduler. Only committed events change task state."""

import fcntl
import json
import shutil
import sqlite3
import subprocess
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
from pathlib import Path

from .adapters import checked, execute
from .plan import MIB, compile_plan, digest, encode, require


class State:
    def __init__(self, db):
        self.db = db
        self.tip = ""
        self.batches = {}
        self.tasks = {}
        self.paused = False
        self.reserved = 0
        for data, checksum in db.execute("SELECT data,checksum FROM events ORDER BY seq"):
            require(digest([self.tip, data]) == checksum, "broken journal chain")
            self.apply(json.loads(data))
            self.tip = checksum
        require(
            db.execute("SELECT checksum FROM head").fetchall() == [(self.tip,)],
            "missing journal events",
        )

    def record(self, op, **fields):
        event = dict(op=op, time_ns=time.time_ns(), **fields)
        data = encode(event)
        self.tip = digest([self.tip, data])
        self.db.execute("INSERT INTO events(data,checksum) VALUES(?,?)", (data, self.tip))
        self.db.execute("UPDATE head SET checksum=?", (self.tip,))
        self.apply(event)

    def apply(self, e):
        op = e["op"]
        if op == "submit":
            plan = e["plan"]
            self.limits = plan["limits"]
            self.batches[plan["name"]] = digest(plan)
            self.reserved += plan["reserved_mib"]
            for task in plan["tasks"]:
                job = digest([e["campaign"], task["key"], task["experiment"]])
                self.tasks[task["key"]] = dict(
                    task, campaign=e["campaign"], job=job, state="queued", attempts=[]
                )
        elif op in ("pause", "resume"):
            self.paused = op == "pause"
        else:
            t = self.tasks[e["key"]]
            if op == "start":
                t["state"] = "running"
                t["attempts"].append(
                    {
                        "id": e["attempt"],
                        "started": e["time_ns"],
                        "state": "running",
                        "recoveries": 0,
                    }
                )
            elif op == "recover":
                t["attempts"][-1]["recoveries"] += 1
            elif op == "finish":
                t["attempts"][-1].update(e["outcome"], finished=e["time_ns"])
                t["state"] = e["outcome"]["state"]
            elif op == "cancel":
                t["state"] = "cancelled"
            elif op == "retry":
                t["state"] = "queued"
            else:
                raise ValueError("unknown journal event")

    def waiting(self, t):
        deps = [s for s in t["after"] if self.tasks[s]["state"] != "completed"]
        if "source" in t:
            p = self.tasks[t["source"]]
            recoverable = (
                t["kind"] == "restore"
                and t["step"] == "latest"
                and p["state"] == "failed"
                and "latest_common_step" in p["attempts"][-1]
            )
            if (
                p["state"] != "completed"
                and not recoverable
                and not (p["state"] == "stopped" and t["kind"] in ("observe", "restore"))
            ):
                deps.append(t["source"])
        return deps

    def status(self):
        rows = {}
        for key, t in self.tasks.items():
            row = {k: v for k, v in t.items() if k not in ("input", "engine", "jobs")}
            if t["state"] == "queued":
                row["waiting_for"] = self.waiting(t)
                if any(
                    rows[s]["state"] in ("cancelled", "failed", "stopped", "blocked")
                    for s in row["waiting_for"]
                ):
                    row["state"] = "blocked"
            if t["state"] == "completed":
                row["selected"] = t["attempts"][-1]["id"]
            rows[key] = row
        return {
            "head": self.tip,
            "paused": self.paused,
            "limits": self.limits,
            "reserved_mib": self.reserved,
            "tasks": rows,
        }

    def select(self, root):
        active = [t for t in self.tasks.values() if t["state"] == "running"]
        if self.paused or len(active) >= self.limits["slots"]:
            return
        free = {k: self.limits[k] - sum(t[k] for t in active) for k in ("host_mib", "device_mib")}
        available = shutil.disk_usage(root).free // MIB - sum(t["disk_mib"] for t in active)
        for t in sorted(self.tasks.values(), key=lambda t: -t["priority"]):
            if t["state"] != "queued" or self.waiting(t):
                continue
            if "source" in t and any(a.get("source") == t["source"] for a in active):
                continue
            if any(t[k] > free[k] for k in free):
                continue
            if t["backend"] != "cpu" and any(a["backend"] == t["backend"] for a in active):
                continue
            if available < t["disk_mib"]:
                if active:
                    continue
                raise ValueError("insufficient free disk, queue retained")
            self.record("start", key=t["key"], attempt=digest([t["job"], len(t["attempts"]) + 1]))
            return t


class Project:
    def __init__(self, root, binary):
        self.root = Path(root).resolve()
        self.binary = Path(binary).resolve()

    @contextmanager
    def transaction(self, create=False):
        path = self.root / "journal.sqlite"
        if create:
            if not path.exists():
                self.root.mkdir(parents=True, exist_ok=True)
                require(
                    path.exists() or not any(self.root.iterdir()),
                    "choose an empty project directory",
                )
        else:
            require(path.is_file(), "project does not exist")
        with closing(sqlite3.connect(path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if (
                create
                and not db.execute("SELECT 1 FROM sqlite_master WHERE name='events'").fetchone()
            ):
                db.execute(
                    "CREATE TABLE events(seq INTEGER PRIMARY KEY,data TEXT NOT NULL,checksum TEXT NOT NULL)"
                )
                db.execute("CREATE TABLE head(checksum TEXT NOT NULL)")
                db.execute("INSERT INTO head VALUES('')")
            state = State(db)
            require(create or state.batches, "empty project")
            yield state

    @contextmanager
    def lease(self):
        # Children retain this open file description if their coordinator dies.
        with (self.root / "scheduler.lock").open("a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("scheduler or worker still active") from None
            yield f.fileno()

    def plan(self, manifest):
        existing = {}
        if (self.root / "journal.sqlite").is_file():
            with self.transaction() as s:
                existing = s.tasks
        plan = compile_plan(manifest, self.binary, existing)
        if existing:
            require(plan["limits"] == s.limits, "project limits are fixed")
            if plan["name"] not in s.batches:
                require(
                    s.reserved + plan["reserved_mib"] <= s.limits["disk_mib"],
                    "project disk budget exhausted",
                )
        return plan

    def submit(self, manifest):
        plan = self.plan(manifest)
        with self.transaction(True) as s:
            if plan["name"] in s.batches:
                require(s.batches[plan["name"]] == digest(plan), "submission name already bound")
            else:
                require(not s.batches or plan["limits"] == s.limits, "project limits are fixed")
                require(
                    s.reserved + plan["reserved_mib"] <= plan["limits"]["disk_mib"],
                    "project disk budget exhausted",
                )
                s.record("submit", plan=plan, campaign=uuid.uuid4().hex)
            return s.status()

    def status(self):
        with self.transaction() as s:
            return s.status()

    def inspect(self, key):
        with self.transaction() as s:
            row = s.status()["tasks"][key]
            row["planned_runs"] = s.tasks[key].get("jobs", [])
        for a in row["attempts"]:
            folder = self.root / "attempts" / a["id"]
            a["path"] = str(folder.relative_to(self.root))
            if "evidence" in a:
                a["report"] = checked(folder / "result", row, a)
        return row

    def control(self, action, key=None, attempt=None):
        with self.transaction() as s:
            if action in ("pause", "resume"):
                if s.paused != (action == "pause"):
                    s.record(action)
            else:
                t = s.tasks[key]
                if action == "cancel":
                    if t["state"] == "cancelled":
                        return s.status()
                    require(t["state"] == "queued", "only queued tasks can be cancelled")
                else:
                    require(
                        action == "retry"
                        and t["state"] == "failed"
                        and t["attempts"][-1]["id"] == attempt,
                        "expected latest failed attempt",
                    )
                    require(
                        not (self.root / "attempts" / attempt / "result/study.lock.json").exists(),
                        "study owns all scientific retries",
                    )
                    require(len(t["attempts"]) < t["max_attempts"], "attempt budget exhausted")
                s.record(action, key=key)
            return s.status()

    def dispatch(self, t, lease, recover):
        folder = self.root / "attempts" / t["attempts"][-1]["id"]
        try:
            source = None
            if "source" in t:
                with self.transaction() as s:
                    parent = s.tasks[t["source"]]
                a = parent["attempts"][-1]
                source = self.root / "attempts" / a["id"] / "result"
                checked(source, parent, a)
            outcome = execute(self.binary, t, folder, source, lease, recover)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            outcome = {"state": "failed", "reason": str(exc)[:1024]}
        with self.transaction() as s:
            s.record("finish", key=t["key"], outcome=outcome)

    def run(self, limit=None, resume=False):
        with self.lease() as lease:
            with self.transaction() as s:
                if resume and s.paused:
                    s.record("resume")
                pending = [t for t in s.tasks.values() if t["state"] == "running"]
                for t in pending:
                    s.record("recover", key=t["key"])
            with ThreadPoolExecutor(max_workers=s.limits["slots"]) as pool:
                active = {pool.submit(self.dispatch, t, lease, True) for t in pending}
                count = 0
                while True:
                    if limit is None or count < limit:
                        with self.transaction() as s:
                            t = s.select(self.root)
                        if t:
                            active.add(pool.submit(self.dispatch, t, lease, False))
                            count += 1
                            continue
                    if not active:
                        break
                    done, active = wait(active, return_when=FIRST_COMPLETED)
                    for future in done:
                        future.result()
            return self.publish(lease, False)

    def publish(self, lease, rebuild):
        from .catalog import publish

        with self.transaction() as s:
            snapshot = s.status()
        for key, t in s.tasks.items():
            if "jobs" in t:
                snapshot["tasks"][key]["jobs"] = t["jobs"]
        publish(self.root, self.binary, snapshot, lease, rebuild)
        return snapshot

    def report(self, rebuild=False):
        with self.lease() as lease:
            return self.publish(lease, rebuild)
