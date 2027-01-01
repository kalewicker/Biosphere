"""SYS16 public CLI, immutable chunks, SQLite recovery and independent format parity."""

import csv
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(sys.argv[1]).resolve()
EX = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0, **env):
    p = subprocess.run(
        [CLI, *map(str, args)],
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, **env},
        timeout=30,
    )
    assert p.returncode == code, (args, p.returncode, p.stderr)
    return p.stderr if code else p.stdout


def query(root, first=0, last=256, *args):
    return json.loads(call("query", root, first, last, *args))


def verify(root):
    report = json.loads((root / "reports/summary.json").read_bytes())
    rows = []
    for d in report["segments"]:
        folder = root / "segments"
        binary = folder / (d["sha256"] + ".parquet")
        text = folder / (d["csv_sha256"] + ".csv")
        for f in (binary, text):
            assert hashlib.sha256(f.read_bytes()).hexdigest() == f.stem
        with text.open() as src:
            chunk = list(csv.DictReader(src))
        assert len(chunk) == d["rows"] == d["sequence_last"] - d["sequence_first"] + 1
        for i, row in enumerate(chunk):
            for col in ("step", "selected", "inherited", "valid"):
                row[col] = int(row[col])
            assert row["step"] == d["first"] + i
            parse = float if d["type"] == "float64" else int
            row["value"] = parse(row["value"]) if row["value"] else None
            row["missing_reason"] = row["missing_reason"] or None
            assert row["valid"] == (row["value"] is not None) == (row["missing_reason"] is None)
        if "--pyarrow" in sys.argv:
            import pyarrow.parquet as pq

            table = pq.read_table(binary)
            assert table.to_pylist() == chunk
            assert str(table.schema.field("value").type) == (
                "double" if parse is float else "int64"
            )
        rows.extend(chunk)
    result = query(root)
    assert result["segments_read"] == len(report["segments"])

    def key(row):
        return row["attempt_id"], row["series"], row["step"]

    assert sorted(result["rows"], key=key) == sorted(rows, key=key)
    return result["rows"]


with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    field = tmp / "field"
    source = tmp / "long.yaml"
    source.write_text((EX / "gray-scott.yaml").read_text().replace("at: 16}", "at: 128}"))
    call("run", source, field)
    all_rows = verify(field)
    assert len(all_rows) == 258
    args = (63, 65, "--series", "center_v", "--selected")
    window = query(field, *args)
    assert window["segments_read"] == 2
    assert window["rows"] == [
        r for r in all_rows if r["series"] == "center_v" and 63 <= r["step"] <= 65
    ]
    assert query(field, 129, 130)["segments_read"] == 0
    for invalid in [(1, 0), ("-1", 2), ("0x", 2), (0, 1, "--run")]:
        call("query", field, *invalid, code=2)

    db = field / "catalog.sqlite"
    conn = sqlite3.connect(db)
    assert not conn.execute("pragma foreign_key_check").fetchall()
    for first, seq in [(63, 200), (200, 63)]:
        try:
            conn.execute(
                """INSERT INTO segments SELECT attempt_id, series, ?, ?, ?, ?, schema,
                          'other',csv_sha256,1,descriptor FROM segments WHERE first=0 LIMIT 1""",
                (first, first, seq, seq),
            )
        except sqlite3.IntegrityError as exc:
            assert "overlapping" in str(exc)
        else:
            raise AssertionError("overlapping range accepted")
    conn.close()

    def files():
        return {f: (f.stat().st_ino, f.stat().st_mtime_ns) for f in (field / "segments").iterdir()}

    before = files()
    db.unlink()
    shutil.rmtree(field / "reports")
    call("reindex", field)
    assert files() == before and verify(field) == all_rows

    # No journal, report, CSV or simulator required for range reads.
    bare = tmp / "bare"
    bare.mkdir()
    src_db = sqlite3.connect(db)
    dst_db = sqlite3.connect(bare / db.name)
    src_db.backup(dst_db)
    src_db.close()
    dst_db.close()
    shutil.copytree(field / "segments", bare / "segments", ignore=shutil.ignore_patterns("*.csv"))
    assert query(bare, *args) == window
    d = next(
        d
        for d in json.loads((field / "reports/summary.json").read_bytes())["segments"]
        if d["first"] == 128 and d["series"] == "center_v"
    )
    for key, suffix in [("csv_sha256", ".csv"), ("sha256", ".parquet")]:
        path = field / "segments" / (d[key] + suffix)
        saved = path.read_bytes()
        path.write_bytes(saved[:-1])
        assert query(field, *args) == window
        if suffix == ".parquet":
            assert "corrupt" in call("query", field, 128, 128, code=2)
        assert "corrupt" in call("reindex", field, code=2)
        assert path.read_bytes() == saved[:-1]
        path.write_bytes(saved)
        path.unlink()
        call("reindex", field)
        assert path.read_bytes() == saved

    # A restored field must keep inherited samples and channel order
    # across independent channel writers, including the final one-row pages.
    restored_field = tmp / "restored-field"
    call("restore", field, 64, restored_field)
    report_file = restored_field / "reports/summary.json"
    raw = report_file.read_bytes()
    report = json.loads(raw)
    assert len(report["sample_streams"]) == len(report["field"]) == 1
    assert [(p["attempt_id"], p["series"], p["first"]) for p in report["segments"]] == [
        (a["attempt_id"], series, first)
        for a in report["attempts"]
        for series in ("center_u", "center_v")
        for first in (0, 64, 128)
    ]
    restored_rows = verify(restored_field)
    assert len(restored_rows) == 258
    assert all(r["inherited"] == int(r["step"] < 64) for r in restored_rows)
    shutil.rmtree(restored_field / "segments")
    call("reindex", restored_field)
    assert report_file.read_bytes() == raw
    assert verify(restored_field) == restored_rows

    # Long field indexing can prepare the new samples while page writers
    # are still running. A late page failure must preserve the old transaction.
    long_field = tmp / "overlap"
    recipe = json.loads(call("plan", EX / "gray-scott.yaml"))["recipe"]
    recipe["execution"]["stop"]["at"] = 1024
    recipe["record"].update(checkpoint_every=1024, snapshot_every=1024)
    long_source = tmp / "overlap.yaml"
    long_source.write_text(json.dumps(recipe))
    call("run", long_source, long_field)
    summary = long_field / "reports/summary.json"
    saved_report = summary.read_bytes()
    pages = json.loads(saved_report)["segments"]
    assert [(p["series"], p["first"]) for p in pages] == [
        (series, step) for series in ("center_u", "center_v") for step in range(0, 1025, 64)
    ]
    tail = long_field / "segments" / (pages[-1]["sha256"] + ".parquet")
    saved_page = tail.read_bytes()
    tail.write_bytes(saved_page[:-1])
    connection = sqlite3.connect(long_field / "catalog.sqlite")
    try:
        # This index disappears with DROP TABLE samples on successful rebuild.
        connection.execute("CREATE INDEX rollback_marker ON samples(step)")
        connection.commit()

        def marker():
            return connection.execute(
                "SELECT count(*) FROM sqlite_schema WHERE name='rollback_marker'"
            ).fetchone()[0]

        assert "corrupt" in call("reindex", long_field, code=2)
        assert marker() == 1 and summary.read_bytes() == saved_report
        assert tail.read_bytes() == saved_page[:-1]
        tail.unlink()
        call("reindex", long_field)
        assert marker() == 0 and summary.read_bytes() == saved_report
        assert tail.read_bytes() == saved_page
        assert connection.execute("SELECT count(*) FROM samples").fetchone() == (1025,)
    finally:
        connection.close()
    assert len(query(long_field, 1023, 1024)["rows"]) == 4

    life = tmp / "life"
    call("run", EX / "life.yaml", life)
    rows = verify(life)
    run = rows[0]["run_id"]
    assert len({r["run_id"] for r in rows}) > 1
    assert query(life, 0, 48, "--run", run)["rows"] == [r for r in rows if r["run_id"] == run]

    stop = tmp / "stop"
    call("run", EX / "growth.yaml", stop, code=1)
    rows = verify(stop)
    assert rows[4]["value"] == 16 and rows[5]["missing_reason"] == "edge_capacity"
    assert not query(stop, 0, 5, "--selected")["rows"]
    child = tmp / "child"
    call("restore", stop, "latest", child, "--edge-cap", 40)
    rows = verify(child)
    assert [r["inherited"] for r in rows] == [1, 1, 1, 1, 0, 0] and rows[-1]["value"] == 32

    failed = tmp / "failed"
    call(
        "run",
        EX / "gray-scott.yaml",
        failed,
        code=1,
        BIOSPHERE_WRITER_POLICY='{"limit_bytes":17000}',
    )
    rows = verify(failed)
    assert len(rows) == 34 and all(not r["valid"] for r in rows)
    batch = tmp / "batch"
    engine = CLI.with_name("seed-square")
    if "--engine" in sys.argv:
        engine = Path(sys.argv[sys.argv.index("--engine") + 1]).resolve()
    if not engine.exists():
        engine = CLI.parents[1] / "libexec/biosphere/seed-square"
    study = tmp / "zero.yaml"
    study.write_text(
        (EX / "acceptance/E01/study.yaml").read_text().replace("[1, 2, 3]", "[0, 2, 3]")
    )
    call("run", study, batch, "--engine", engine)
    rows = verify(batch)
    assert any(r["value"] == 0 and r["valid"] for r in rows)
    assert len(rows) == 4 and sum(r["valid"] for r in rows) == 3
    assert len(query(batch, 0, 0, "--selected")["rows"]) == 3
