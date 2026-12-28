"""SYS17 mixed-outcome reconciliation, cited evidence and offline reconstruction."""

import csv
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

CLI = Path(sys.argv[1]).resolve()
EX = Path(__file__).resolve().parents[2] / "examples"


def project(*args, code=0):
    proc = subprocess.run(
        [CLI, "project", *args], capture_output=True, text=True, check=False, timeout=60
    )
    assert proc.returncode == code, (args, proc.returncode, proc.stderr)
    return proc.stderr if code == 2 else json.loads(proc.stdout)


def links(report, root):
    targets = re.findall(r"\]\(([^)]+)\)", report.read_text())
    assert targets
    for rel in targets:
        assert not Path(rel).is_absolute()
        path = (report.parent / unquote(rel)).resolve(strict=True)
        assert root.resolve() in path.parents and path.is_file()
        with path.open("rb") as stream:
            stream.read(1)
        yield path


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    root = tmp / "campaign with spaces"
    source = EX / "acceptance/E01/study.yaml"
    tasks = []
    for fault in ("kill_first", "malformed", "exit"):
        recipe = tmp / (fault + ".yaml")
        recipe.write_text(source.read_text().replace("kill_first", fault))
        tasks.append({"id": fault, "kind": "study", "recipe": str(recipe), "engine": "seed-square"})
    for name, recipe in (("growth", "growth"), ("life", "life"), ("cancelled", "gray-scott")):
        tasks.append({"id": name, "kind": "study", "recipe": str(EX / (recipe + ".yaml"))})
    tasks.append(
        {
            "id": "blocked",
            "kind": "study",
            "recipe": str(EX / "gray-scott.yaml"),
            "after": ["cancelled"],
        }
    )
    doc = json.loads((EX / "project.json").read_bytes())
    doc.update(name="ledger", tasks=tasks)
    manifest = tmp / "manifest.json"
    manifest.write_text(json.dumps(doc))
    project("submit", root, manifest)
    project("cancel", root, "ledger/cancelled")
    project("report", root)
    md = root / "reports/summary.md"
    assert "| Total | 14 | 0 | 0 | 0 | 0 | 0 | 0 | 14 | 0 | 0 | 0 |" in md.read_text()
    snapshot = project("run", root, code=1)
    text = md.read_text()
    assert "| Total | 14 | 12 | 9 | 1 | 2 | 1 | 0 | 2 | 1 | 13 | 3 |" in text
    assert "| ledger/kill_first | 3 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 1 | 4 | 1 |" in text
    for reason in ("worker_signal", "edge_capacity", "invalid_output", "nonzero_exit"):
        assert reason in text
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM planned").fetchone() == (14,)
        assert dict(db.execute("SELECT state,count(*) FROM runs GROUP BY state")) == {
            "completed": 9,
            "failed": 2,
            "stopped": 1,
        }
        attempts = dict(db.execute("SELECT id,selected FROM run_attempts"))
        assert len(attempts) == 13 and sum(attempts.values()) == 9
        assert all(f"`{aid}`" in text for aid in attempts)
        artifacts = {
            (root / "attempts" / a / "result" / p).resolve(): h
            for a, p, h in db.execute("SELECT * FROM artifacts")
        }
    targets = set(links(md, root))
    assert targets <= artifacts.keys()
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == artifacts[p] for p in targets)
    results = {json.loads(p.read_bytes())["attempt_id"] for p in targets if p.name == "result.json"}
    assert len(results) == 10 and {a for a, selected in attempts.items() if selected} <= results
    assert {p for p in artifacts if p.suffix in (".csv", ".parquet")} <= targets
    missing = Counter()
    for p in targets:
        if p.suffix == ".csv":
            with p.open() as stream:
                for row in csv.DictReader(stream):
                    if row["valid"] == "0":
                        assert row["value"] == ""
                        missing[row["missing_reason"]] += 1
    assert missing == Counter(worker_signal=1, edge_capacity=1, invalid_output=1, nonzero_exit=1)
    for child in root.glob("attempts/*/result/reports/summary.md"):
        assert list(links(child, child.parents[1]))
    shutil.rmtree(root / "reports")
    (root / "catalog.sqlite").unlink()
    assert project("reindex", root) == snapshot
    assert md.read_text() == text
    moved = tmp / "offline copy"
    shutil.copytree(root, moved)
    moved_targets = set(links(moved / "reports/summary.md", moved))
    assert {p.relative_to(moved.resolve()) for p in moved_targets} == {
        p.relative_to(root.resolve()) for p in targets
    }
    damaged = next(p for p in targets if p.suffix == ".parquet")
    damaged.unlink()
    assert "changed evidence" in project("report", root, code=2)
    assert md.read_text() == text
