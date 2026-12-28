"""Read-only study exports. No provider discovery or code from the archive."""

import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from . import lifecycle
from .adapters import checked, report_path
from .plan import digest, encode, file_id, require, unique

FORMAT = "biosphere.project-history.v1"


def inventory(root):
    files = {}
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink() and (p.is_dir() or p.is_file()), "invalid history entry")
        if p.is_file() and p != root / "migration.json":
            files[p.relative_to(root).as_posix()] = file_id(p)
    return files


def snapshot(root):
    from .project import State

    original = root / "original"
    journal = original / "journal.sqlite"
    require(journal.is_file(), "missing original journal")
    with closing(sqlite3.connect(journal.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        state = State(db)
        identity = lifecycle.read(db)
        view = state.status()
        for key, row in view["tasks"].items():
            require(row["state"] != "running", "recover interrupted work before export")
            row["planned_runs"] = state.tasks[key].get("jobs", [])
            for attempt in row["attempts"]:
                aid = attempt["id"]
                require(re.fullmatch("[0-9a-f]{64}", aid), "invalid historical attempt ID")
                if "evidence" in attempt:
                    folder = original / "attempts" / aid / "result"
                    checked(folder, row, attempt)
                    attempt["report"] = (folder / report_path(row)).relative_to(root).as_posix()
    return {"format": FORMAT, "project": identity, **view}


def read(root, task=None, expected=None):
    root = Path(root).resolve(strict=True)
    manifest = root / "migration.json"
    require(manifest.is_file() and not manifest.is_symlink(), "missing migration report")
    raw = manifest.read_bytes()
    migration = json.loads(raw, object_pairs_hook=unique)
    require(migration["format"] == FORMAT, "unsupported project history")
    require(raw == encode(migration).encode(), "noncanonical migration report")
    checksum = digest(migration)
    require(expected is None or checksum == expected, "unexpected migration digest")
    files = inventory(root)
    require(migration["files"] == files, "changed history files")
    pins = {k: v for k, v in files.items() if k.startswith("pins/")}
    view = snapshot(root)
    require(
        migration["head"] == view["head"]
        and migration["pins"] == pins
        and files["history.json"] == digest(view),
        "inconsistent project history",
    )
    result = view if task is None else view["tasks"][task]
    if task is not None:
        for attempt in result["attempts"]:
            if "report" in attempt:
                path = attempt["report"]
                attempt["report_path"] = path
                attempt["report"] = json.loads((root / path).read_bytes())
    return {**result, "pins": pins, "migration_sha256": checksum}


def export(project, destination, pins=()):
    dest = Path(destination).absolute()
    require(not dest.exists() and not dest.is_symlink(), "choose a new history destination")
    dest = dest.resolve()
    require(not dest.is_relative_to(project.root), "destination inside project")
    require((project.root / "journal.sqlite").is_file(), "project does not exist")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with (
        project.lease(),
        project.transaction() as state,
        tempfile.TemporaryDirectory(dir=dest.parent, prefix=".biosphere-history-") as tmp,
    ):
        require(
            all(t["state"] != "running" for t in state.tasks.values()),
            "recover interrupted work before export",
        )
        require(
            not (project.root / "journal.sqlite-wal").exists(),
            "checkpoint journal WAL before export",
        )
        stage = Path(tmp) / "history"
        original = stage / "original"
        original.mkdir(parents=True)
        files = {}

        def copy(source, target):
            require(not source.is_symlink(), "cannot export symbolic links")
            if source.is_dir():
                target.mkdir()
                for item in source.iterdir():
                    copy(item, target / item.name)
                return
            require(source.is_file(), "expected ordinary file")
            files[target.relative_to(stage).as_posix()] = file_id(source)
            shutil.copyfile(source, target)

        for item in ("journal.sqlite", "attempts", "reports"):
            source = project.root / item
            if source.exists() or source.is_symlink():
                copy(source, original / item)
        (stage / "pins").mkdir()
        for pin in pins:
            source = Path(pin)
            require(source.is_file() and not source.is_symlink(), "pin an ordinary file")
            target = stage / "pins" / source.name
            require(not target.exists(), "duplicate pin name")
            copy(source, target)
        view = snapshot(stage)
        require(view["head"] == state.tip, "incomplete journal snapshot")
        (stage / "history.json").write_bytes(encode(view).encode())
        files["history.json"] = digest(view)
        migration = {
            "format": FORMAT,
            "head": state.tip,
            "files": files,
            "pins": {k: v for k, v in files.items() if k.startswith("pins/")},
        }
        (stage / "migration.json").write_bytes(encode(migration).encode())
        receipt = read(stage, expected=digest(migration))
        dest.mkdir()
        try:
            stage.replace(dest)
        except OSError:
            dest.rmdir()
            raise
        return {
            "format": FORMAT,
            "head": state.tip,
            "files": len(files),
            "pins": receipt["pins"],
            "migration_sha256": receipt["migration_sha256"],
        }
