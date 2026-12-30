"""Project journal and local scheduler. Only committed events change task state."""

import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager, suppress
from pathlib import Path

from . import lifecycle
from .adapters import PublicationDeferred, checked, execute
from .plan import MIB, NATIVE, compile_plan, digest, encode, public_plan, require


def disk_bytes(root):
    total = 0
    for folder, _, files in os.walk(root):
        for name in files:
            try:
                st = (Path(folder) / name).lstat()
            except FileNotFoundError:
                continue  # a publisher renamed a staging file
            total += max(st.st_size, st.st_blocks * 512)
    return total


class State:
    def __init__(self, db, root=None):
        self.root = root
        self.fork_reports = {}
        self.db = db
        self.tip = ""
        self.batches = {}
        self.limits = None
        self.sequence = None
        self.search_stop = None
        self.grants = {}
        self.controller = None
        self.revoked = False
        self.decisions = {}
        self.pins = {}
        self.spent = {"actions": 0, "disk_mib": 0, "trials": 0, "run_seconds": 0}
        self.looks = []
        self.search_archives = {}
        self.cohort_times = []
        self.archive_index = []
        self.tasks = {}
        self.revisions = {}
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
        if op == "sequence":
            self.sequence = e["registration"]
            self.limits = self.sequence["limits"]
        elif op == "stop_search":
            self.search_stop = e["time_ns"]
        elif op == "research_grant":
            grant = e["grant"]
            self.limits = e["plan"]["limits"]
            self.grants[grant["id"]] = {
                "grant": grant,
                "plan": e["plan"],
                "paused": False,
                "revoked": False,
            }
        elif op == "research_submission":
            self.grants[e["grant_id"]]["submission"] = e["review"]
        elif op == "research_pause":
            self.grants[e["grant_id"]]["paused"] = e["paused"]
        elif op == "research_revoke":
            self.grants[e["grant_id"]]["revoked"] = True
        elif op == "controller_grant":
            self.controller = e["grant"]
            self.granted_ns = e["time_ns"]
        elif op == "controller_revoke":
            self.revoked = True
        elif op == "controller_decision":
            decision = e["decision"]
            self.decisions[decision["id"]] = decision
            if decision["status"] == "issued":
                for key, value in decision["cost"].items():
                    self.spent[key] += value
        elif op == "controller_checkpoint":
            decision = self.decisions[e["identity"]]
            require(
                decision["status"] == "issued" and digest(e["pins"]) == decision["payload_sha256"],
                "invalid checkpoint receipt",
            )
            self.pins[e["identity"]] = e["pins"]
            self.reserved += decision["cost"]["disk_mib"]
        elif op == "search_archive":
            snapshot = e["snapshot"]
            key = snapshot["id"]
            require(
                key not in self.search_archives
                and key == digest({k: v for k, v in snapshot.items() if k != "id"})
                and (
                    snapshot["parent"] in self.search_archives
                    if self.search_archives
                    else snapshot["parent"] is None
                ),
                "broken archive lineage",
            )
            self.search_archives[key] = snapshot
            self.archive_index.append(
                {
                    "id": key,
                    "parent": snapshot["parent"],
                    "time_ns": e["time_ns"],
                    "descriptor": snapshot["scale"]["version"],
                    "occupied": len(snapshot["champions"]),
                }
            )
        elif op == "look":
            self.looks.append(e["decision"])
            if (
                self.sequence
                and self.sequence["method"] == "search.v1"
                and "results" in e["decision"]
            ):
                self.cohort_times.append(e["time_ns"])
        elif op == "submit":
            plan = e["plan"]
            self.limits = plan["limits"]
            self.batches[plan["name"]] = digest(plan)
            self.reserved += plan["reserved_mib"]
            for task in plan["tasks"]:
                job = digest([e["campaign"], task["key"], task["experiment"]])
                self.revisions[task["key"]] = 0
                self.tasks[task["key"]] = dict(
                    task, campaign=e["campaign"], job=job, state="queued", attempts=[]
                )
        elif op in ("pause", "resume"):
            self.paused = op == "pause"
        else:
            t = self.tasks[e["key"]]
            self.revisions[e["key"]] += 1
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
            elif op == "hold":
                t["state"] = "held"
            elif op in ("retry", "release"):
                t["state"] = "queued"
            else:
                raise ValueError("unknown journal event")

    def target(self, key):
        task = self.tasks[key]
        return {
            "key": key,
            "job": task["job"],
            "revision": self.revisions[key],
            "attempt": task["attempts"][-1]["id"] if task["attempts"] else None,
        }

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

    def fork_block(self, task):
        """Verify the selected parent once per snapshot, before spending a fork attempt."""
        if task["kind"] != "fork":
            return None
        parent = self.tasks[task["source"]]
        if parent["state"] != "completed":
            return None  # waiting() handles terminal and transient dependencies
        attempt = parent["attempts"][-1]
        aid = attempt["id"]
        if aid not in self.fork_reports:
            folder = self.root / "attempts" / aid / "result"
            try:
                self.fork_reports[aid] = checked(folder, parent, attempt)
            except (OSError, ValueError, KeyError, TypeError):
                self.fork_reports[aid] = None
        report = self.fork_reports[aid]
        if report is None:
            return "parent evidence missing or changed"
        runs = report["runs"]
        if task["profile"] == "life":
            spec = json.loads(task["input"])
            if not isinstance(spec, dict):
                return "invalid fork selector"
            runs = [
                r
                for r in runs
                if r["treatment"] == spec.get("treatment") and r["seed"] == spec.get("seed")
            ]
            step = spec.get("tick")
        else:
            step = task["step"]
        if len(runs) != 1 or runs[0]["state"] != "completed":
            return "parent run unavailable"
        if not any(
            c["run_id"] == runs[0]["run_id"] and c["step"] == step for c in report["checkpoints"]
        ):
            return "parent checkpoint unavailable"
        return None

    def task_rows(self, campaign=None):
        rows = {}
        for key, t in self.tasks.items():
            if campaign is not None and t["campaign"] != campaign:
                continue
            row = {k: v for k, v in t.items() if k not in ("input", "engine", "jobs")}
            if t["state"] == "queued":
                row["waiting_for"] = self.waiting(t)
                if any(
                    rows[s]["state"] in ("cancelled", "failed", "stopped", "blocked")
                    for s in row["waiting_for"]
                ):
                    row["state"] = "blocked"
            # Offline v1 history reproduces the journal view without live admission checks.
            if (
                self.root is not None
                and t["state"] in ("queued", "running")
                and t["kind"] == "fork"
            ):
                reason = self.fork_block(t)
                if reason:
                    row["state"] = "blocked"
                    row["waiting_for"] = list(
                        dict.fromkeys([*row.get("waiting_for", []), t["source"]])
                    )
                    row["block_reason"] = reason
                if row["state"] == "blocked" and not t["attempts"]:
                    row["blocked_arms"] = [
                        "control",
                        "sham",
                        "intervention" if t["profile"] == "life" else "treatment",
                    ]
            if t["state"] == "completed":
                row["selected"] = t["attempts"][-1]["id"]
            rows[key] = row
        return rows

    def search_costs(self):
        rows = {}
        for key, t in self.tasks.items():
            usage = [ms for a in t["attempts"] for ms in a.get("usage_ms", {}).values()]
            spent = sum(ms for ms in usage if ms is not None)
            pending = t["state"] in ("queued", "held", "running")
            unknown = None in usage or any(not a.get("usage_ms") for a in t["attempts"])
            bound = t["worker_bound_ms"]
            rows[key] = {
                "reserved_ms": bound,
                "spent_ms": spent,
                "held_ms": max(0, bound - spent) if unknown or pending else 0,
                "unreconciled": unknown,
                "disk_reserved_mib": t["disk_mib"] * t["max_attempts"],
                "attempt_bytes": sum(a.get("attempt_bytes", 0) for a in t["attempts"]),
            }
        return {
            "stop_ns": self.search_stop,
            "tasks": rows,
            "totals": {
                k: sum(row[k] for row in rows.values())
                for k in (
                    "reserved_ms",
                    "spent_ms",
                    "held_ms",
                    "disk_reserved_mib",
                    "attempt_bytes",
                )
            },
        }

    def status(self):
        rows = self.task_rows()
        return {
            **(
                {"search_archives": self.archive_index, "cohort_times_ns": self.cohort_times}
                if self.archive_index
                else {}
            ),
            **(
                {
                    "controller": {
                        "grant": self.controller,
                        "granted_ns": self.granted_ns,
                        "revoked": self.revoked,
                        "spent": self.spent,
                        "decisions": self.decisions,
                    }
                }
                if self.controller
                else {}
            ),
            **(
                {
                    "research_grants": {
                        k: {field: v for field, v in scope.items() if field != "plan"}
                        for k, scope in self.grants.items()
                    }
                }
                if self.grants
                else {}
            ),
            **(
                {"search_budget": self.search_costs()}
                if self.sequence
                and self.sequence["method"] == "search.v1"
                and all("worker_bound_ms" in t for t in self.tasks.values())
                else {}
            ),
            **({"sequence": self.sequence, "looks": self.looks} if self.sequence else {}),
            "head": self.tip,
            "paused": self.paused,
            "limits": self.limits,
            "reserved_mib": self.reserved,
            "budget_warning": self.reserved * 100
            >= self.limits["disk_mib"] * self.limits.get("warn_percent", 70),
            "tasks": rows,
        }

    def storage(self, root):
        budget = self.limits["disk_mib"] * MIB
        reserve = self.limits.get("reserve_mib", 4) * MIB
        free = shutil.disk_usage(root).free
        used = disk_bytes(root / "attempts") + sum(len(encode(data)) for data in self.pins.values())
        pending = 0
        for t in self.tasks.values():
            if t["state"] == "running":
                folder = root / "attempts" / t["attempts"][-1]["id"]
                pending += max(0, t["disk_mib"] * MIB - disk_bytes(folder))
        available = max(0, min(free - reserve, budget - used) - pending)
        return {
            "budget_bytes": budget,
            "used_bytes": used,
            "filesystem_free_bytes": free,
            "recovery_reserve_bytes": reserve,
            "active_remaining_bytes": pending,
            "available_bytes": available,
            "warning": used * 100 >= budget * self.limits.get("warn_percent", 70),
            "protect": used * 100 >= budget * self.limits.get("protect_percent", 85),
        }

    def controller_expired(self):
        age = time.time_ns() - self.granted_ns
        return not 0 <= age < self.controller["policy"]["budget"]["elapsed_seconds"] * 10**9

    def select(self, root, only=None, *, grant_id=None):
        active = [t for t in self.tasks.values() if t["state"] == "running"]
        if self.search_stop is not None or self.paused or len(active) >= self.limits["slots"]:
            return
        free = {k: self.limits[k] - sum(t[k] for t in active) for k in ("host_mib", "device_mib")}
        space = None
        for t in sorted(self.tasks.values(), key=lambda t: -t["priority"]):
            assigned = t["campaign"] if t["campaign"] in self.grants else None
            if assigned != grant_id:
                continue
            if only is not None and t["key"] != only:
                continue
            if t["state"] != "queued" or self.waiting(t):
                continue
            if "source" in t and any(a.get("source") == t["source"] for a in active):
                continue
            if any(t[k] > free[k] for k in free):
                continue
            if t["backend"] != "cpu" and any(a["backend"] == t["backend"] for a in active):
                continue
            if self.fork_block(t):
                continue
            if space is None:
                space = self.storage(root)
            if space["protect"] or space["available_bytes"] < t["disk_mib"] * MIB:
                if active:
                    continue
                raise ValueError(
                    "disk protection active or insufficient free disk, queue retained. Check project storage"
                )
            if t["campaign"] in self.decisions and (self.revoked or self.controller_expired()):
                self.record("cancel", key=t["key"], reason="controller authority ended")
                continue
            self.record("start", key=t["key"], attempt=digest([t["job"], len(t["attempts"]) + 1]))
            return t


class Project:
    def __init__(self, root, binary):
        self.root = Path(root).resolve()
        self.binary = Path(binary).resolve()

    def create(self, name=None):
        metadata = lifecycle.identity(self.root.name if name is None else name)
        with self.transaction(create=True, allow_empty=True) as s:
            require(not s.tip and lifecycle.read(s.db) is None, "project already exists")
            lifecycle.save(s.db, metadata)
            return lifecycle.describe(metadata, s)

    def _metadata(self, **updates):
        with self.transaction(allow_empty=True) as s:
            metadata = lifecycle.read(s.db)
            if metadata is None:
                # Assign legacy projects their first ID without rewriting events.
                metadata = lifecycle.identity(self.root.name)
                lifecycle.save(s.db, metadata)
            if updates:
                metadata.update(updates)
                lifecycle.save(s.db, metadata)
            return lifecycle.describe(metadata, s)

    def open(self):
        return self._metadata()

    def rename(self, name):
        return self._metadata(name=lifecycle.title(name))

    def archive(self, archived=True):
        require(type(archived) is bool, "invalid archive flag")
        return self._metadata(archived=archived)

    def export(self, destination, pins=()):
        from .history import export

        return export(self, destination, pins)

    @staticmethod
    def history(directory, task=None, expected=None):
        from .history import read

        return read(directory, task, expected)

    def duplicate(self, destination, name=None):
        return lifecycle.duplicate(self, destination, name)

    @contextmanager
    def transaction(self, create=False, allow_empty=False):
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
            state = State(db, self.root)
            if create and not allow_empty and lifecycle.read(db) is None:
                lifecycle.save(db, lifecycle.identity(self.root.name))
            require(
                create
                or state.batches
                or state.grants
                or state.sequence
                or (allow_empty and lifecycle.read(db) is not None),
                "empty project",
            )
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
            with self.transaction(allow_empty=True) as s:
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

    def preview(self, manifest):
        return public_plan(self.plan(manifest))

    def journal(self):
        """Read one verified snapshot, including the exact bytes covered by each checksum."""
        with self.transaction(allow_empty=True) as state:
            events = [
                {"seq": seq, "data": data, "checksum": checksum}
                for seq, data, checksum in state.db.execute(
                    "SELECT seq,data,checksum FROM events ORDER BY seq"
                )
            ]
            return {"head": state.tip, "events": events}

    def submit(self, manifest):
        plan = self.plan(manifest)
        with self.transaction(True) as s:
            require(not s.sequence, "sequential project admits registered batches only")
            if plan["name"] in s.batches:
                require(s.batches[plan["name"]] == digest(plan), "submission name already bound")
            else:
                require(not s.limits or plan["limits"] == s.limits, "project limits are fixed")
                require(
                    s.reserved + plan["reserved_mib"] <= plan["limits"]["disk_mib"],
                    "project disk budget exhausted",
                )
                s.record("submit", plan=plan, campaign=uuid.uuid4().hex)
            return s.status()

    def status(self):
        with self.transaction(allow_empty=True) as s:
            if not s.tip:
                return {
                    "head": "",
                    "paused": False,
                    "limits": None,
                    "reserved_mib": 0,
                    "budget_warning": False,
                    "tasks": {},
                }
            return s.status()

    def storage(self):
        with self.transaction() as s:
            return s.storage(self.root)

    def progress(self, key):
        with self.transaction() as s:
            task = s.status()["tasks"][key]
        require(task["profile"] == "external", "progress requires an external study")
        level = task.get("adapter_level", 1)
        capabilities = {
            name: level >= minimum
            for name, minimum in (
                ("progress", 2),
                ("pause", 3),
                ("restore", 3),
                ("inspect", 4),
                ("patch", 5),
            )
        }
        result = {
            "adapter_level": level,
            "available": level >= 2,
            "attempts": [],
            "capabilities": capabilities,
        }
        if level >= 2 and task["attempts"]:
            attempt = task["attempts"][-1]
            campaign = self.root / "attempts" / attempt["id"] / "result"
            if (campaign / "study.lock.json").is_file():
                proc = subprocess.run(
                    [self.binary / "biosphere", "progress", campaign],
                    capture_output=True,
                    check=False,
                )
                require(proc.returncode == 0, proc.stderr.decode(errors="replace")[:1024])
                result = json.loads(proc.stdout)
                require(result["adapter_level"] == level, "adapter level mismatch")
            else:
                require("evidence" not in attempt, "missing external campaign")
        return dict(result, task=key, state=task["state"])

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

    def validate_action(self, action, t, attempt):
        if action == "cancel":
            require(t["state"] in ("queued", "held"), "only queued tasks can be cancelled")
        elif action == "hold":
            require(t["state"] == "queued", "only queued tasks can be held")
        elif action == "release":
            require(t["state"] == "held", "expected held task")
        else:
            require(
                action == "retry" and t["state"] == "failed" and t["attempts"][-1]["id"] == attempt,
                "expected latest failed attempt",
            )
            require(
                not (self.root / "attempts" / attempt / "result/study.lock.json").exists(),
                "study owns all scientific retries",
            )
            require(len(t["attempts"]) < t["max_attempts"], "attempt budget exhausted")

    def control(self, action, key=None, attempt=None):
        with self.transaction() as s:
            if action == "stop-search":
                require(
                    s.sequence and s.sequence["method"] == "search.v1", "expected a search project"
                )
                if s.search_stop is None:
                    require(not s.looks[-1]["stop"], "search already terminal")
                    s.record("stop_search")
                    for t in s.tasks.values():
                        if t["state"] in ("queued", "held"):
                            s.record("cancel", key=t["key"], reason="operator stopped search")
            elif action in ("pause", "resume"):
                if s.paused != (action == "pause"):
                    s.record(action)
            else:
                t = s.tasks[key]
                if action == "cancel" and t["state"] == "cancelled":
                    return s.status()
                self.validate_action(action, t, attempt)
                s.record(action, key=key)
            return s.status()

    def control_batch(self, project_id, action, targets):
        """Validate every selected task before atomically journaling a batch."""
        with self.transaction() as s:
            identity = lifecycle.read(s.db)
            require(
                identity and identity["id"] == project_id and not identity["archived"],
                "Project identity changed or archived",
            )
            keys = [t["key"] for t in targets]
            require(keys and len(keys) == len(set(keys)), "Select distinct tasks")
            for target in targets:
                key = target["key"]
                require(key in s.tasks and target == s.target(key), f"Stale selection for {key}")
                self.validate_action(action, s.tasks[key], target["attempt"])
            batch = digest([project_id, action, targets])
            for key in keys:
                s.record(action, key=key, batch=batch)
            return s.status()

    def dispatch(self, t, lease, recover, interactive=None):
        folder = self.root / "attempts" / t["attempts"][-1]["id"]
        try:
            source = None
            if "source" in t:
                with self.transaction() as s:
                    parent = s.tasks[t["source"]]
                a = parent["attempts"][-1]
                source = self.root / "attempts" / a["id"] / "result"
                checked(source, parent, a)
            outcome = execute(self.binary, t, folder, source, lease, recover, interactive)
        except PublicationDeferred:
            # Leave the launch open. The next drain reconciles the engine
            # journal, including any failed attempt, before selecting children.
            raise
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            outcome = {"state": "failed", "reason": str(exc)[:1024]}
        if "worker_bound_ms" in t:
            outcome["attempt_bytes"] = disk_bytes(folder)
        with self.transaction() as s:
            s.record("finish", key=t["key"], outcome=outcome)

    def run(self, limit=None, resume=False, interactive=False, *, only=None):
        with self.lease() as lease:
            with self.transaction() as s:
                project_id = lifecycle.read(s.db)["id"] if interactive else None
                if resume and s.paused:
                    s.record("resume")
                pending = [t for t in s.tasks.values() if t["state"] == "running"]
                require(only is None or not pending, "Recover interrupted tasks in the queue first")
                pending = [t for t in pending if not s.fork_block(t)]
                for t in pending:
                    s.record("recover", key=t["key"])
            with ThreadPoolExecutor(max_workers=s.limits["slots"]) as pool:
                active = {pool.submit(self.dispatch, t, lease, True) for t in pending}
                count = 0
                while True:
                    if limit is None or count < limit:
                        with self.transaction() as s:
                            t = s.select(self.root, only)
                        if t:
                            active.add(pool.submit(self.dispatch, t, lease, False, project_id))
                            count += 1
                            continue
                    if not active:
                        break
                    # Monitoring must not change admission decisions or fail a job.
                    while True:
                        with suppress(OSError):
                            os.utime(lease, None)
                        done, active = wait(active, timeout=2, return_when=FIRST_COMPLETED)
                        if done:
                            break
                    for future in done:
                        future.result()
            return self.publish(lease, False)

    def publish(self, lease, rebuild):
        from .catalog import publish, rebuild_result

        # Pin the journal snapshot, then read evidence outside the write lock.
        with self.transaction() as state:
            tasks = state.tasks
        if rebuild:
            for task in tasks.values():
                if task["kind"] in NATIVE:
                    for attempt in task["attempts"]:
                        if "evidence" in attempt:
                            root = self.root / "attempts" / attempt["id"] / "result"
                            rebuild_result(self.binary, root, task, attempt, lease)
        snapshot = state.status()
        for key, t in tasks.items():
            if "jobs" in t:
                snapshot["tasks"][key]["jobs"] = t["jobs"]
        publish(self.root, snapshot)
        return snapshot

    def report(self, rebuild=False):
        with self.lease() as lease:
            return self.publish(lease, rebuild)
