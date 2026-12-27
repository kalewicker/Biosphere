"""Offline project metadata. Keep presentation changes out of the scientific journal."""

import json
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

from .adapters import checked
from .plan import encode, require


def title(value):
    require(
        isinstance(value, str) and 1 <= len(value.strip()) <= 128 and value.isprintable(),
        "expected a printable project name of 1 to 128 characters",
    )
    return value.strip()


def identity(name, source=None):
    return {"id": uuid.uuid4().hex, "name": title(name), "archived": False, "source": source}


def save(db, metadata):
    db.execute(
        "CREATE TABLE IF NOT EXISTS project_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), data TEXT NOT NULL)"
    )
    db.execute("INSERT OR REPLACE INTO project_identity VALUES(1,?)", (encode(metadata),))


def read(db):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_identity'"
    ).fetchone():
        return None
    row = db.execute("SELECT data FROM project_identity WHERE singleton=1").fetchone()
    require(row, "missing project identity")
    data = json.loads(row[0])
    require(
        uuid.UUID(hex=data["id"]).hex == data["id"]
        and type(data["archived"]) is bool
        and title(data["name"]) == data["name"],
        "invalid project identity",
    )
    return data


def describe(metadata, state):
    return {
        **metadata,
        "head": state.tip,
        "tasks": len(state.tasks),
        "attempts": sum(len(t["attempts"]) for t in state.tasks.values()),
    }


def copy_entry(src, dest):
    require(not src.is_symlink(), "cannot duplicate symbolic link: " + str(src))
    if src.is_dir():
        dest.mkdir()
        for item in src.iterdir():
            copy_entry(item, dest / item.name)
    else:
        require(src.is_file(), "cannot duplicate special file: " + str(src))
        shutil.copy2(src, dest)


def duplicate(project, destination, name):
    dest = Path(destination).absolute()
    require(not dest.is_symlink() and not dest.exists(), "choose a new destination")
    dest = dest.resolve()
    require(not dest.is_relative_to(project.root), "destination inside project")
    label = title(name if name is not None else dest.name)
    project.open()
    with project.lease(), project.transaction(allow_empty=True) as state:
        require(
            all(t["state"] != "running" for t in state.tasks.values()),
            "recover interrupted work before duplicating",
        )
        parent = read(state.db)
        metadata = identity(label, {"id": parent["id"], "head": state.tip})
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".biosphere-copy-") as tmp:
            stage = Path(tmp) / "project"
            stage.mkdir()
            for item in project.root.iterdir():
                if item.name in {
                    "journal.sqlite",
                    "journal.sqlite-wal",
                    "journal.sqlite-shm",
                    "journal.sqlite-journal",
                    "scheduler.lock",
                }:
                    continue
                copy_entry(item, stage / item.name)
            # The scheduler lease protects result files. BEGIN IMMEDIATE
            # pins the journal while a separate reader backs up committed pages.
            uri = (project.root / "journal.sqlite").as_uri() + "?mode=ro"
            with (
                closing(sqlite3.connect(uri, uri=True)) as reader,
                closing(sqlite3.connect(stage / "journal.sqlite")) as target,
                target,
            ):
                reader.backup(target)
                save(target, metadata)
            for task in state.tasks.values():
                for attempt in task["attempts"]:
                    if "evidence" in attempt:
                        checked(stage / "attempts" / attempt["id"] / "result", task, attempt)
            # Reserve a new name exclusively before publishing on the same filesystem.
            dest.mkdir()
            try:
                stage.replace(dest)
            except OSError:
                dest.rmdir()
                raise
        return describe(metadata, state)
