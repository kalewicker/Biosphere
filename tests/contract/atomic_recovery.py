"""SYS14. Kill native writers and SQLite indexers at publication boundaries."""

import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI, WRITER = (Path(p).resolve() for p in sys.argv[1:])
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
PUBLICATION = (
    "data_open",
    "data_partial",
    "data_written",
    "staged",
    "data_renamed",
    "data",
    "manifest_open",
    "manifest_partial",
    "manifest_written",
    "before",
    "manifest_renamed",
    "after",
)
TRANSACTION = (
    "begin",
    "schema",
    "runs",
    "attempts",
    "branches",
    "checkpoints",
    "watermarks",
    "samples",
    "segments",
    "before_commit",
    "committed",
)


def run(*args, code=0, phase="", step=0):
    result = subprocess.run(
        list(map(str, args)),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env=dict(os.environ, E03_PHASE=phase, E03_STEP=str(step)),
    )
    assert result.returncode == code, (phase, args, result.stderr[:500])


def summary(root):
    return json.loads((root / "reports/summary.json").read_bytes())


def inspect(db_path):
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return {
            table: sorted(db.execute(f"SELECT * FROM {table}").fetchall())
            for table in (
                "runs",
                "attempts",
                "branches",
                "checkpoints",
                "sample_streams",
                "samples",
                "segments",
            )
        }


def streams(root, inherited, end):
    report = summary(root)
    tables = inspect(root / "catalog.sqlite")
    found = {}
    assert len(report["sample_streams"]) == len(report["attempts"]) == len(tables["sample_streams"])
    for entry in report["sample_streams"]:
        attempt = entry["attempt_id"]
        assert (entry["first"], entry["last"], entry["inherited"]) == (0, end, inherited)
        assert (attempt, entry["series"], 0, end, inherited, entry["manifest_sha256"]) in tables[
            "sample_streams"
        ]
        assert any(
            row[:3] == (attempt, end, entry["manifest_sha256"]) for row in tables["checkpoints"]
        )
        values = [
            (step, json.loads(raw)) for owner, step, raw in tables["samples"] if owner == attempt
        ]
        assert values == list(enumerate(entry["values"])) and len(values) == end + 1
        (run_id,) = (a["run_id"] for a in report["attempts"] if a["attempt_id"] == attempt)
        found[run_id] = entry["values"]
    return found


def interrupt_index(folder, parent, child):
    # Start with the earlier, fully committed generation. Kill the actual
    # catalog writer while replacing all tables with a distinct later one.
    before = inspect(parent / "catalog.sqlite")
    after = inspect(child / "catalog.sqlite")
    assert before != after and before["samples"] != after["samples"]
    for phase in TRANSACTION:
        db = folder / (phase + ".sqlite")
        shutil.copy2(parent / "catalog.sqlite", db)
        run(
            WRITER, "--index", db, child / "reports/summary.json", phase=phase, code=-signal.SIGKILL
        )
        assert inspect(db) == (after if phase == "committed" else before), phase
        run(WRITER, "--index", db, child / "reports/summary.json")
        assert inspect(db) == after


def exercise(base, engine, source, period, stop, ext, series):
    folder = base / engine
    folder.mkdir()
    fault = folder / "biosphere"
    shutil.copy2(CLI, fault)
    shutil.copy2(WRITER, folder / ("biosphere-" + engine))
    recipe = folder / "study.yaml"
    recipe.write_text((EXAMPLES / source).read_text().replace("edge_cap: 20", "edge_cap: 40"))
    clean = folder / "clean"
    run(CLI, "run", recipe, clean)
    expected = streams(clean, 0, stop)
    baseline = summary(clean)
    if engine == "field":
        # Exercise the catalog writer in isolation with values which lose
        # information when SQL converts JSON reals to decimal text.
        precision = summary(clean)
        samples = precision["sample_streams"][0]
        samples["values"][:4] = [1.0000000000000002, 0.12345678901234568, -0.0, 1.0]
        fixture = folder / "precision.json"
        fixture.write_text(json.dumps(precision))
        db = folder / "precision.sqlite"
        run(WRITER, "--index", db, fixture)
        actual = [
            json.loads(raw)
            for owner, _, raw in inspect(db)["samples"]
            if owner == samples["attempt_id"]
        ]
        assert json.dumps(actual) == json.dumps(samples["values"]), actual[:4]
    for attempt in baseline["attempts"]:
        path = clean / attempt["path"] / "output/evidence.json"
        assert expected[attempt["run_id"]] == json.loads(path.read_bytes())[series]
    target = 2 * period
    for phase in PUBLICATION:
        parent = folder / phase
        run(fault, "run", recipe, parent, phase=phase, step=target, code=1)
        doc = summary(parent)
        assert all(a["code"] == signal.SIGKILL for a in doc["attempts"])
        selected = target if phase in ("manifest_renamed", "after") else period
        assert streams(parent, 0, selected) == {k: v[: selected + 1] for k, v in expected.items()}
        for attempt in doc["attempts"]:
            out = parent / attempt["path"] / "output"
            assert (out / f"{target}.{ext}").exists() == (PUBLICATION.index(phase) >= 4)
            assert (out / f"{target}.manifest.json").exists() == (selected == target)
            if phase.endswith("_partial"):
                suffix = ext if phase == "data_partial" else "manifest.json"
                assert (out / f"{target}.{suffix}.tmp").stat().st_size > 0
        # No derived metadata is needed for selecting an orphaned commit.
        (parent / "catalog.sqlite").unlink()
        (parent / "reports/summary.json").unlink()
        child = folder / (phase + "-child")
        run(CLI, "restore", parent, "latest", child)
        assert summary(child)["restore"]["tick"] == selected
        assert streams(child, selected, stop) == expected
        for attempt in summary(child)["attempts"]:
            final = Path(attempt["path"]) / "output" / f"{stop}.{ext}"
            assert (child / final).read_bytes() == (clean / final).read_bytes()
        run(CLI, "reindex", parent, code=1)
        assert summary(parent) == doc
        run(CLI, "reindex", child)
        assert streams(child, selected, stop) == expected
    interrupt_index(folder, parent, child)
    grandchild = folder / "grandchild"
    run(CLI, "restore", child, "latest", grandchild)
    assert streams(grandchild, stop, stop) == expected

    if engine == "life":
        # Locally consistent metadata must also match the sealed terminal trace.
        changed = folder / "changed"
        shutil.copytree(clean, changed)
        path = next(changed.rglob(f"{stop}.manifest.json"))
        record = json.loads(path.read_bytes())
        record["samples"][0] += 1
        packed = json.dumps(record["samples"], separators=(",", ":")).encode()
        record["sample_sha256"] = hashlib.sha256(packed).hexdigest()
        path.write_text(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
        run(CLI, "reindex", changed, code=2)
        run(CLI, "restore", changed, stop, folder / "invalid", code=2)
        run(CLI, "restore", changed, "latest", folder / "safe")
        assert streams(folder / "safe", stop - period, stop) == expected
    if engine == "field":
        horizon = folder / "long"
        recipe.write_text(
            recipe.read_text().replace("at: 16", "at: 256").replace("every: 4", "every: 64")
        )
        run(CLI, "run", recipe, horizon)
        streams(horizon, 0, 256)
        assert 4096 < next(horizon.rglob("256.manifest.json")).stat().st_size <= 16384

    # A complete payload cannot rescue a torn measurement prefix.
    marker = next(parent.rglob(f"{target}.manifest.json"))
    data = json.loads(marker.read_bytes())
    data["samples"].pop(0)
    marker.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n")
    fallback = folder / "fallback"
    run(CLI, "restore", parent, "latest", fallback)
    assert streams(fallback, period, stop) == expected


with TemporaryDirectory() as tmp:
    exercise(Path(tmp), "life", "life.yaml", 12, 48, "life", "counts")
    exercise(Path(tmp), "field", "gray-scott.yaml", 4, 16, "field", "centers")
    exercise(Path(tmp), "hypergraph", "growth.yaml", 1, 5, "hg", "live_counts")
