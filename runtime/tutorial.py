"""W01 walkthrough. Reconstruct evidence from the journal and private Museum on reopen."""

import json
import subprocess
from html import escape

from . import gallery, museum, regions, visual
from .analysis import Dataset
from .comparison import Comparison, fingerprint
from .plan import digest, encode, file_id, require
from .timeline import Timeline

MODEL = "starter/model"


def coordinates(frame):
    return [(i % frame.width, i // frame.width) for i, v in enumerate(frame.raw[28:]) if v]


def progress(lib, uid):
    with lib.db() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS tutorials(project TEXT PRIMARY KEY, data TEXT, checksum TEXT)"
        )
        row = db.execute("SELECT data,checksum FROM tutorials WHERE project=?", (uid,)).fetchone()
    if row:
        data = json.loads(row[0])
        require(digest([uid, data]) == row[1], "Changed tutorial links")
        return data
    return {}


class Guide:
    def __init__(self, lib, entry):
        self.lib, self.entry = lib, entry
        self.uid = entry["id"]
        self.project = lib.project(entry)
        self.db = museum.Museum(lib)
        self.state = progress(lib, self.uid)
        recipe = self.project.root / "starter/study.yaml"
        require(
            file_id(recipe) == gallery.card("boundary")["study_sha256"],
            "Expected original W01 study",
        )
        self.plan = json.loads(
            subprocess.check_output(
                [lib.binary / "biosphere", "plan", recipe, "--dry-run"], timeout=30
            )
        )
        task = self.project.inspect(MODEL)
        require(
            task["kind"] == "study" and task["study"] == self.plan["study_sha256"],
            "Unexpected queued study",
        )
        self.boundaries = {
            job["treatment"]: self.plan["models"][job["model_sha256"]]["parameters"]["boundary"]
            for job in self.plan["jobs"]
        }
        self.fixture = json.loads((gallery.ROOT / "tests/fixtures/expected.json").read_text())[
            "torus"
        ][4]
        self.stage = 0
        require(not self.state or task["state"] == "completed", "Missing completed parent")
        if task["state"] == "completed":
            self.observe()
        if "cell" in self.state:
            self.check_fork()
        if "card" in self.state:
            self.preview()
        if "transfer" in self.state:
            self.verify_transfer()

    def save(self, **fields):
        data = {**self.state, **fields}
        with self.lib.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT checksum FROM tutorials WHERE project=?", (self.uid,)
            ).fetchone()
            require(
                (not old and not self.state) or (old and old[0] == digest([self.uid, self.state])),
                "Reopen the changed tutorial",
            )
            db.execute(
                "INSERT OR REPLACE INTO tutorials VALUES(?,?,?)",
                (self.uid, encode(data), digest([self.uid, data])),
            )
        self.state = data

    def run(self, key):
        self.lib.refresh(self.entry)
        if self.project.inspect(key)["state"] == "queued":
            self.project.run(limit=1, only=key)
        require(self.project.inspect(key)["state"] == "completed", "Check task status in the queue")

    def rows(self, key):
        task = self.project.inspect(key)
        require(
            task["state"] == "completed" and len(task["attempts"]) == 1,
            "Missing unique completed attempt",
        )
        return self.lib.streams(
            self.lib.refresh(self.entry), only_attempt=task["attempts"][0]["id"]
        )

    def observe(self):
        check = gallery.verify(self.lib.binary, self.project.root)
        require(check["slug"] == "boundary" and check["passed"], "W01 fixture failed")
        rows = {r["treatment"]: r for r in self.rows(MODEL)}
        self.parent = rows["torus"]
        self.timeline = Timeline(self.lib, self.entry, self.parent)
        self.torus = next(l for l in self.timeline.lanes if l.row["treatment"] == "torus")
        self.tracks = Dataset(self.lib, self.entry, self.parent).observers["live_cells"]
        require(
            (self.timeline.count_change, self.timeline.grid_change) == (25, 28)
            and 24 in self.timeline.anchors,
            "Unexpected W01 timeline",
        )
        self.original = self.torus.recorded(4)
        self.pin = self.torus.recorded(24)
        self.stage = 1

    def fork(self, cell):
        require(cell in coordinates(self.pin), "Choose an occupied cell")
        draft = regions.Draft(self.pin).preview("erase", [cell])
        key = regions.submit(self.project, self.parent, draft)
        self.run(key)
        self.check_fork(key, cell)
        self.save(key=key, cell=list(cell))

    def check_fork(self, key=None, cell=None):
        key = key or self.state["key"]
        x, y = cell or self.state["cell"]
        comparison = Comparison(Timeline(self.lib, self.entry, self.rows(key)[0]), 24)
        ref = comparison.fork["reference"]
        commands = [
            [],
            *[[{"operation": "set_cell", "x": x, "y": y, "old": 1, "new": v}] for v in (1, 0)],
        ]
        require(
            ref["attempt"] == self.parent["worker"]
            and ref["run"] == self.parent["run"]
            and comparison.commands == commands
            and comparison.start == 24,
            "Wrong fork source or commands",
        )
        start = comparison.frames(24)
        require(
            start[0].raw == self.pin.raw and comparison.difference(start) == (1, [[x, y, 1, 0]]),
            "Wrong effective edit",
        )
        comparison.difference(comparison.frames(28))
        self.comparison = comparison
        self.stage = 4

    def specimen(self):
        source = {k: self.parent[k] for k in ("task", "attempt", "worker", "run")}
        return museum.capture(visual.World(self.original, dict(source, project=self.uid)))

    def preserve(self):
        self.save(card=self.db.add("W01 · Glider at tick 4", self.specimen()))
        self.preview()

    def preview(self):
        key = self.state["card"]
        require(self.db.get(key) == self.specimen(), "Wrong Museum source")
        self.transfer = self.db.preview(key, dx=2, dy=1)
        self.stage = 5

    def restore(self):
        fresh = self.db.confirm(self.transfer)
        self.save(transfer=fresh.source["transfer"])
        self.verify_transfer()

    def verify_transfer(self):
        require(
            any(
                digest(item) == self.state["transfer"]
                and item["status"] == "restored"
                and item["details"] == self.transfer.receipt()
                for item in self.db.history(self.state["card"])
            ),
            "Missing matching transfer",
        )
        require(
            museum.shifted(self.torus.recorded(8), 2, 1) == self.transfer.restored[4].raw[28:],
            "Translated grid differs at step four",
        )
        self.stage = 6

    def report(self):
        # Recheck all source links, even when the window has remained open.
        current = Guide(self.lib, self.entry)
        require(
            current.state == self.state and current.stage == 6, "Incomplete or changed tutorial"
        )
        return current.render()

    def render(self):
        c = self.comparison
        fork = {
            t: {
                "different_cells": c.difference(c.frames(t))[0],
                "counts": c.counts(t),
                "sha256": list(map(fingerprint, c.frames(t))),
            }
            for t in (24, 28)
        }
        sections = {
            "recipe": self.plan["recipe"],
            "timeline": {
                l.row["treatment"]: {
                    "worker": l.row["worker"],
                    "counts": l.trace["counts"],
                    "frames": l.row["frames"],
                }
                for l in self.timeline.lanes
            },
            "fork": {
                "parent": {k: self.parent[k] for k in ("attempt", "run", "worker")},
                "child_attempt": c.lanes[0].row["attempt"],
                "commands": c.commands,
                "comparison": fork,
            },
            "museum": {
                "links": self.state,
                "source": self.specimen(),
                "receipt": self.transfer.receipt(),
            },
        }
        links = " · ".join(f'<a href="#{k}">{k.title()}</a>' for k in sections)
        details = "".join(
            f'<h2 id="{k}">{k.title()}</h2><pre>{escape(json.dumps(v, indent=2))}</pre>'
            for k, v in sections.items()
        )
        return f"""<!doctype html><meta charset="utf-8"><title>W01 · The edge of the world</title>
        <style>body{{max-width:56em;margin:3em auto;font:16px/1.6 sans-serif;color:#163739}}
        pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef5f1;padding:1em}}</style>
        <h1>The edge of the world</h1>{links}
        <p>Life · torus (periodic) and wall (fixed zero). Tick 4 matches L1 at {coordinates(self.original)}.
        Counts first differ at tick 25. The first differing saved grids are at tick 28.</p>
        <p>Control, sham and edit in order. Control and sham agree at both ticks.
        Clearing {self.state["cell"]} at tick 24 changes one cell immediately.
        At tick 28 the edit differs from control at {fork[28]["different_cells"]} sites.</p>
        <p>Original tick 4 restored at (+2,+1) into an empty torus. After four steps the entire grid
        matches original tick 8 under translation. This checks one pattern and geometry.</p>{details}"""
