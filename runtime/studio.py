"""Read-only project observations and a separate, per-user Studio library."""

import json
import re
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from pathlib import Path

from . import lifecycle
from .plan import digest, require
from .project import Project, State

ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    sqlite3.Error,
    subprocess.SubprocessError,
)


@contextmanager
def reader(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        yield db


def snapshot(root, expected=None, ancestor=None):
    root = Path(root).resolve(strict=True)
    with reader(root / "journal.sqlite") as db:
        state = State(db, root)
        identity = lifecycle.read(db)
        require(identity, "Open this legacy project with biosphere project open first")
        require(not expected or identity["id"] == expected, "Project identity changed")
        if ancestor:
            require(
                db.execute("SELECT 1 FROM events WHERE checksum=?", (ancestor,)).fetchone(),
                "Saved journal digest is absent",
            )
        view = lifecycle.describe(identity, state)
        rows = state.status()["tasks"] if state.tip else {}
    # Release the SQLite snapshot before measuring storage or opening worker streams.
    result = dict(
        view,
        path=str(root),
        paused=state.paused,
        jobs=[],
        storage=None,
        heartbeat=None,
        limits=None,
    )
    if state.tip:
        result.update(storage=state.storage(root), limits=state.limits)
    for key, t in rows.items():
        row = {
            k: t[k] for k in ("profile", "state", "backend", "disk_mib", "host_mib", "device_mib")
        }
        row.update(key=key, attempts=[a["id"] for a in t["attempts"]])
        result["jobs"].append(row)
    lease = root / "scheduler.lock"
    if lease.exists() and any(j["state"] == "running" for j in result["jobs"]):
        result["heartbeat"] = lease.stat().st_mtime
    return result


class Library:
    def __init__(self, folder, binary):
        self.binary = Path(binary).resolve()
        folder = Path(folder).expanduser().resolve()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = folder / "studio.sqlite"
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS recent(
                id TEXT PRIMARY KEY,path TEXT UNIQUE,name TEXT,head TEXT,opened INTEGER,
                archived INTEGER,note TEXT DEFAULT '')""")
            db.execute("""CREATE TABLE IF NOT EXISTS seen(
                stream TEXT PRIMARY KEY,seq INTEGER,prefix TEXT)""")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def recents(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM recent ORDER BY opened DESC")]

    def remember(self, root, relink=None):
        root = Path(root).resolve()
        require(not self.path.is_relative_to(root), "Store the Studio library outside the project")
        view = snapshot(root, relink)
        with self.db() as db:
            prior = db.execute("SELECT path,head FROM recent WHERE id=?", (view["id"],)).fetchone()
            if prior:
                if prior["path"] != str(root):
                    require(
                        relink and not Path(prior["path"]).exists(),
                        "Project ID collision. Relink a missing folder or duplicate the copy with a fresh ID.",
                    )
                view = snapshot(root, view["id"], prior["head"])
            else:
                require(not relink, "Unknown project to relink")
            db.execute(
                """INSERT INTO recent(id,path,name,head,opened,archived) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET path=excluded.path,name=excluded.name,
                head=excluded.head,opened=excluded.opened,archived=excluded.archived""",
                (
                    view["id"],
                    str(root),
                    view["name"],
                    view["head"],
                    time.time_ns(),
                    view["archived"],
                ),
            )
        return view

    def note(self, uid, text):
        require(len(text) <= 4096, "Note exceeds 4096 characters")
        with self.db() as db:
            db.execute("UPDATE recent SET note=? WHERE id=?", (text, uid))

    def refresh(self, entry):
        view = snapshot(entry["path"], entry["id"], entry["head"])
        if all(view[k] == entry[k] for k in ("head", "name", "archived")):
            return view
        with self.db() as db:
            db.execute(
                """UPDATE recent SET head=?,name=?,archived=?
                WHERE id=? AND path=? AND head=?""",
                (
                    view["head"],
                    view["name"],
                    view["archived"],
                    view["id"],
                    view["path"],
                    entry["head"],
                ),
            )
        return view

    def streams(self, view, active_only=False, only_attempt=None):
        rows = []
        for job in view["jobs"]:
            if job["profile"] not in {"external", "life", "field", "hypergraph"}:
                continue
            if active_only and job["state"] != "running":
                continue
            for attempt in job["attempts"][-1:] if active_only else job["attempts"]:
                if only_attempt and attempt != only_attempt:
                    continue
                require(re.fullmatch("[a-f0-9]{64}", attempt), "Invalid attempt ID")
                campaign = Path(view["path"]) / "attempts" / attempt / "result"
                if not (campaign / "study.lock.json").is_file():
                    continue
                proc = subprocess.run(
                    [self.binary / "biosphere", "progress", campaign, "--samples"],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                require(proc.returncode == 0, proc.stderr.decode(errors="replace")[:512])
                for run in json.loads(proc.stdout)["attempts"]:
                    stream = digest(
                        [view["id"], job["key"], attempt, run["run_id"], run["attempt_id"]]
                    )
                    points = run["points"]
                    with self.db() as db:
                        saved = db.execute(
                            "SELECT seq,prefix FROM seen WHERE stream=?", (stream,)
                        ).fetchone()
                    seq = saved["seq"] if saved else 0
                    require(
                        seq <= len(points)
                        and (not saved or digest(points[:seq]) == saved["prefix"]),
                        "Previously displayed sample history changed",
                    )
                    rows.append(
                        {
                            "stream": stream,
                            "task": job["key"],
                            "attempt": attempt,
                            "worker": run["attempt_id"],
                            "profile": job["profile"],
                            "ordinal": run["ordinal"],
                            "frames": run.get("frames", {}),
                            "seed": run.get("seed"),
                            "treatment": run.get("treatment"),
                            "run": run["run_id"],
                            "sealed": run["sealed"],
                            "points": points,
                            "seen": seq,
                        }
                    )
        return rows

    def acknowledge(self, row):
        # A slow window must never roll a second, more recent reader backwards.
        points = row["points"]
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT seq,prefix FROM seen WHERE stream=?", (row["stream"],)
            ).fetchone()
            if prior:
                if prior["seq"] > len(points):
                    return
                require(prior["prefix"] == digest(points[: prior["seq"]]), "Sample prefix changed")
            db.execute(
                "INSERT OR REPLACE INTO seen VALUES(?,?,?)",
                (row["stream"], len(points), digest(points)),
            )

    def project(self, entry):
        self.refresh(entry)
        return Project(entry["path"], self.binary)

    def archive_counts(self, entry):
        view = self.refresh(entry)
        count = 0
        catalog = Path(view["path"]) / "catalog.sqlite"
        if catalog.exists():
            with reader(catalog) as db:
                count = db.execute("SELECT count(*) FROM checkpoints").fetchone()[0]
        references = 0
        for other in self.recents():
            try:
                with reader(Path(other["path"]) / "journal.sqlite") as db:
                    source = lifecycle.read(db)["source"]
                    references += int(bool(source and source["id"] == entry["id"]))
            except ERRORS:
                continue
        pins = Path(view["path"]) / "pins"
        return references, count, sum(p.is_file() for p in pins.rglob("*"))


def observe(library, selected):
    cards = []
    streams = []
    for entry in library.recents():
        try:
            view = library.refresh(entry)
            entry["archived"] = view["archived"]
            entry["name"] = view["name"]
            entry["view"] = view
            attached = entry["id"] == selected
            rows = library.streams(view, active_only=not attached)
            if attached:
                streams = rows
            for job in view["jobs"]:
                if job["state"] == "running":
                    candidates = [
                        r for r in rows if r["attempt"] == job["attempts"][-1] and r["points"]
                    ]
                    if candidates:
                        latest = next((r for r in candidates if not r["sealed"]), candidates[-1])
                        job["latest"] = latest["points"][-1]
        except ERRORS as error:
            entry["error"] = str(error)
        cards.append(entry)
    return cards, streams


def queue_example(binary, root, recipe, engine=None):
    from tempfile import TemporaryDirectory

    task = {"id": "model", "kind": "study", "recipe": str(Path(recipe).resolve(strict=True))}
    if engine:
        task["engine"] = str(Path(engine).resolve(strict=True))
    doc = {
        "version": 1,
        "name": "studio",
        "tasks": [task],
        "limits": {"slots": 1, "host_mib": 1024, "device_mib": 512, "disk_mib": 512},
    }
    require(not root.exists(), "Choose a new project folder")
    with TemporaryDirectory() as folder:
        manifest = Path(folder) / "project.json"
        manifest.write_text(json.dumps(doc))
        return Project(root, binary).submit(manifest)
