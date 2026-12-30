"""Private append-only notes and self-contained observation selections."""

import json
import os
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from .plan import digest, encode, require
from .visual import Store


def freeze(interval, provenance, cohort, tick, lane, image, visual=None):
    """Capture the exact chart selection before the user starts typing."""
    selection = interval.selection(provenance)
    require((tick, lane) in interval.rows, "Choose a sample in the selected range")
    require(image.startswith(b"\x89PNG\r\n\x1a\n"), "Expected a PNG chart")
    workers = [t.row["worker"] for t in interval.tracks]
    require(len(workers) == len(set(workers)), "Duplicate worker in selection")
    query = {
        "project": provenance["project_id"],
        "task": interval.tracks[0].row["task"],
        "project_attempt": interval.tracks[0].row["attempt"],
        "observer": interval.definition["observer"],
        "cohort": cohort,
        "workers": workers,
        "window": selection["window"],
    }
    require(
        all(
            t.row["attempt"] == query["project_attempt"] and t.row["task"] == query["task"]
            for t in interval.tracks
        ),
        "Mixed project attempts",
    )
    return {
        "schema": "biosphere.notebook.evidence.v1",
        "query": query,
        "bookmark": interval.tracks[lane].record(tick),
        "visual": visual,
        "selection": selection,
        "plot_sha256": sha256(image).hexdigest(),
    }


def visual_copy(library, key, name):
    world, layout, checksum = Store(library).snapshot(key)
    data = {"world": world.record(), "layout": layout}
    require(digest([key, name, data]) == checksum, "Visual bookmark changed")
    return {"id": key, "name": name, "sha256": checksum, "data": data}


class Notebook:
    def __init__(self, library):
        self.library = library
        with library.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS notebook_evidence(
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, png BLOB NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS notebook_notes(
                id TEXT PRIMARY KEY, parent TEXT UNIQUE, payload TEXT NOT NULL)""")

    def save(self, title, author, tags, markdown, *, evidence=None, image=None, parent=None):
        title, author = title.strip(), author.strip()
        tags = sorted({t.strip().casefold() for t in tags if t.strip()})
        require(0 < len(title) <= 160 and 0 < len(author) <= 120, "Enter a title and author")
        require(
            len(tags) <= 32 and all(len(t) <= 64 for t in tags),
            "Use up to 32 tags of at most 64 characters",
        )
        require(
            markdown.strip() and len(markdown) <= 100000,
            "Enter up to 100000 characters of Markdown",
        )
        if parent is not None:
            require(
                evidence is None and image is None, "Revisions must keep their original evidence"
            )
            _, evidence, image = self.open(parent)
        require(
            evidence and image and sha256(image).hexdigest() == evidence["plot_sha256"],
            "Chart digest mismatch",
        )
        ref = digest(evidence)
        note = {
            "schema": "biosphere.notebook.note.v1",
            "parent": parent,
            "title": title,
            "author": author,
            "tags": tags,
            "markdown": markdown,
            "evidence": ref,
            "created": datetime.now(UTC).isoformat(),
        }
        key = digest(note)
        with self.library.db() as db:
            db.execute(
                "INSERT OR IGNORE INTO notebook_evidence VALUES(?,?,?)",
                (ref, encode(evidence), image),
            )
            stored = db.execute(
                "SELECT payload,png FROM notebook_evidence WHERE id=?", (ref,)
            ).fetchone()
            require(tuple(stored) == (encode(evidence), image), "Stored evidence changed")
            try:
                db.execute("INSERT INTO notebook_notes VALUES(?,?,?)", (key, parent, encode(note)))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Revision already exists. Reopen the newest note.") from exc
        return key

    @staticmethod
    def decode(row):
        require(row, "Notebook entry unavailable")
        note = json.loads(row["payload"])
        require(
            digest(note) == row["id"] and note["parent"] == row["parent"],
            "Notebook entry digest mismatch",
        )
        return note

    def entries(self, search=""):
        with self.library.db() as db:
            for row in db.execute("SELECT * FROM notebook_notes ORDER BY rowid DESC"):
                note = self.decode(row)
                if (
                    search.strip().casefold()
                    in " ".join(
                        [note["title"], note["author"], note["markdown"], *note["tags"]]
                    ).casefold()
                ):
                    yield row["id"], note

    def open(self, key):
        with self.library.db() as db:
            note = self.decode(
                db.execute("SELECT * FROM notebook_notes WHERE id=?", (key,)).fetchone()
            )
            row = db.execute(
                "SELECT payload,png FROM notebook_evidence WHERE id=?", (note["evidence"],)
            ).fetchone()
        require(row, "Frozen evidence unavailable")
        data = json.loads(row["payload"])
        require(
            digest(data) == note["evidence"]
            and sha256(row["png"]).hexdigest() == data["plot_sha256"],
            "Frozen evidence digest mismatch",
        )
        return note, data, row["png"]

    def export(self, path):
        # Validate each object before publishing. Never replace an existing export.
        keys = [k for k, _ in self.entries()]
        require(keys, "No notebook entries")
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            stage = Path(folder) / "notebook.zip"
            with stage.open("xb") as out:
                with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    seen = set()
                    for key in keys:
                        note, data, image = self.open(key)
                        archive.writestr(f"notes/{key}.json", encode(note))
                        archive.writestr(f"notes/{key}.md", note["markdown"])
                        ref = note["evidence"]
                        if ref not in seen:
                            archive.writestr(f"evidence/{ref}.json", encode(data))
                            archive.writestr(f"evidence/{ref}.png", image)
                            seen.add(ref)
                    archive.writestr(
                        "index.json", encode({"schema": "biosphere.notebook.v1", "notes": keys})
                    )
                out.flush()
                os.fsync(out.fileno())
            os.link(stage, path)
