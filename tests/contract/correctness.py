"""Regressions for the five c890e63 audit findings. No persistent campaigns."""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(sys.argv[1]).resolve()
PYARROW = "--pyarrow" in sys.argv
LIFE = ROOT / "examples/life.yaml"


def call(*args, cli=CLI, status=0):
    p = subprocess.run(
        [cli, *map(str, args)], text=True, capture_output=True, check=False, timeout=30
    )
    assert p.returncode == status, (args, p.returncode, p.stdout, p.stderr)
    return p.stderr if status else p.stdout


def read(path):
    return json.loads(path.read_bytes())


def summary(root):
    return read(root / "reports/summary.json")


def recipe(folder, name, doc):
    path = folder / f"{name}.yaml"
    path.write_text(json.dumps(doc))
    return path


def exports(root):
    report = summary(root)
    directory = root / "reports"
    with (directory / "summary.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(report["runs"])
    for row, run in zip(rows, report["runs"], strict=True):
        assert row["campaign_id"] == report["campaign_id"]
        assert row["run_id"] == run["run_id"] and row["state"] == run["state"]
        assert row["treatment"] == run["treatment"] and int(row["seed"]) == run["seed"]
        assert row["endpoint"] == "final_live_count"
        assert row["value"] == str(run.get("value", ""))
    path = directory / "summary.parquet"
    data = path.read_bytes()
    assert data[:4] == data[-4:] == b"PAR1"
    if PYARROW:
        import pyarrow.parquet as pq

        decoded = pq.read_table(path).to_pylist()
        for row, actual in zip(rows, decoded, strict=True):
            expected = {}
            for key, value in row.items():
                if not value:
                    expected[key] = None
                elif key in ("seed", "value", "first_count_difference", "first_frame_difference"):
                    expected[key] = int(value)
                else:
                    expected[key] = value
            assert expected == actual, (expected, actual)
    return rows


def comparisons(tmp):
    doc = json.loads(call("plan", LIFE))["recipe"]
    for pair in (["wall", "wall"], ["torus"], ["wall", "torus", "wall"]):
        doc["analysis"]["compare"] = pair
        path = recipe(tmp, "invalid", doc)
        assert "distinct" in call("validate", path, status=2)
        assert "distinct" in call("run", path, tmp / "rejected", status=2)
        assert not (tmp / "rejected").exists()
    doc["analysis"]["compare"] = ["torus", "wall"]
    doc["replication"]["seeds"] = [18, 17]
    doc["treatments"].reverse()
    # The extra arm matches wall. The first two jobs are both wall.
    doc["treatments"].insert(1, dict(doc["treatments"][0], id="other"))
    path = recipe(tmp, "pairs", doc)
    root = tmp / "paired"
    call("run", path, root)
    report = summary(root)
    rows = exports(root)
    assert report["completed"] == 6 and "comparison" not in report
    assert [p["seed"] for p in report["comparisons"]] == [18, 17]
    for pair in report["comparisons"]:
        assert pair["status"] == "complete" and pair["treatments"] == ["torus", "wall"]
        assert pair["first_count_difference"] == 25 and pair["first_frame_difference"] == 28
        for i, role in enumerate(("left", "right")):
            (row,) = [r for r in rows if r["run_id"] == pair["run_ids"][i]]
            assert row["comparison_role"] == role and row["paired_run_id"] == pair["run_ids"][1 - i]
            assert row["treatment"] == pair["treatments"][i] and int(row["seed"]) == pair["seed"]
            assert row["first_count_difference"] == "25" and row["first_frame_difference"] == "28"
    assert all(not row["comparison_role"] for row in rows if row["treatment"] == "other")
    reports = root / "reports"
    original = {p.name: p.read_bytes() for p in reports.iterdir()}
    for p in reports.iterdir():
        p.unlink()
    call("reindex", root)
    assert {p.name: p.read_bytes() for p in reports.iterdir()} == original

    doc["analysis"]["compare"] = ["other", "wall"]
    equal = tmp / "equal"
    call("run", recipe(tmp, "equal", doc), equal)
    for pair in summary(equal)["comparisons"]:
        assert pair["status"] == "complete"
        assert pair["first_count_difference"] is None and pair["first_frame_difference"] is None
    exports(equal)


def retention(tmp):
    doc = json.loads(call("plan", LIFE))["recipe"]
    doc["record"].update(keep=["latest"])
    doc["record"]["observations"][1]["every"] = 8
    path = recipe(tmp, "latest", doc)
    storage = json.loads(call("plan", path))["storage"]
    assert storage["retained_checkpoints"] == [48]
    root = tmp / "retained"
    call("run", path, root)
    report = summary(root)
    assert report["comparison"]["first_frame_difference"] == 32
    assert storage["snapshot_bytes"] == sum(p.stat().st_size for p in root.rglob("*.life"))
    for row, trace in zip(report["runs"], report["life"], strict=True):
        folder = root / row["source"] / "output"
        assert trace["checkpoints"] == [48]
        assert trace["frames"] == list(range(0, 49, 8))
        assert (
            set(trace["sha256"])
            == {p.stem for p in folder.glob("*.life")}
            == set(map(str, trace["frames"]))
        )
    # Prevent publication of the next checkpoint. Its predecessor must survive.
    interrupted = tmp / "interrupted"
    (interrupted / "24.life").mkdir(parents=True)
    source = root / report["runs"][0]["source"]
    error = call(source / "input.json", interrupted, cli=CLI.with_name("biosphere-life"), status=1)
    assert "cannot publish" in error and "24.life" in error
    assert (interrupted / "12.life").stat().st_size == 127
    assert not (interrupted / "evidence.json").exists()
    for tick in (12, 24, 36):
        assert "no checkpoint" in call("restore", root, tick, tmp / "unavailable", status=2)
    assert "no committed checkpoint" in call(
        "fork", root, ROOT / "examples/life-fork.json", tmp / "unavailable", status=2
    )
    call("restore", root, 48, tmp / "restored")
    assert [r["value"] for r in summary(tmp / "restored")["runs"]] == [5, 4]
    call("reindex", root)
    assert summary(root) == report
    doc["record"]["keep"] = ["initial", "latest", "pinned"]
    doc["analysis"]["outputs"] = ["markdown"]
    pinned = tmp / "pinned"
    call("run", recipe(tmp, "pinned", doc), pinned)
    assert summary(pinned)["life"][0]["checkpoints"] == [0, 24, 48]
    assert {p.suffix for p in (pinned / "reports").iterdir()} == {".json", ".md"}
    assert not list(pinned.rglob("12.life"))
    call("restore", pinned, 24, tmp / "child")
    doc["record"]["pinned_ticks"] = [12]
    explicit = tmp / "explicit"
    call("run", recipe(tmp, "explicit", doc), explicit)
    assert summary(explicit)["life"][0]["checkpoints"] == [0, 12, 24, 48]
    assert (interrupted / "12.life").read_bytes() == next(
        explicit.glob(
            "runs/" + summary(explicit)["runs"][0]["run_id"] + "/attempts/1/output/12.life"
        )
    ).read_bytes()
    call("fork", explicit, ROOT / "examples/life-fork.json", tmp / "branches")
    assert summary(tmp / "branches")["comparison"]["control_matches_parent"]
    doc["record"]["pinned_ticks"] = [13]
    assert "scheduled" in call("plan", recipe(tmp, "invalid", doc), status=2)
    del doc["record"]["pinned_ticks"]
    doc["record"]["keep"] = ["initial"]
    assert "latest" in call("plan", recipe(tmp, "invalid", doc), status=2)


def preflight_and_failure(tmp):
    isolated = tmp / "biosphere"
    shutil.copy2(CLI, isolated)
    for name, engine in (("life", "life"), ("gray-scott", "field"), ("hypergraph", "hypergraph")):
        path = ROOT / f"examples/{name}.yaml"
        worker = tmp / f"biosphere-{engine}"
        for args in (("plan", path, "--dry-run"), ("run", path, tmp / "missing")):
            message = call(*args, cli=isolated, status=2)
            assert "required cpu" in message and worker.name in message
        assert not (tmp / "missing").exists()
        worker.write_text("#!/bin/sh\nexit 1\n")
        worker.chmod(0o755)
        assert "preflight failed" in call("plan", path, cli=isolated, status=2)
    # Real nonzero exit after preflight for one member of one pair.
    worker = tmp / "biosphere-life"
    worker.write_text(f"""#!{sys.executable}
import json, os, sys
if sys.argv[1] != '--preflight':
    with open(sys.argv[1]) as f:
        job = json.load(f)
    if job['seed'] == 18 and job['model']['parameters']['boundary'] == 'fixed_zero':
        sys.exit(9)
os.execv({str(CLI.with_name("biosphere-life"))!r}, sys.argv)
""")
    root = tmp / "failed"
    call("run", tmp / "pairs.yaml", root, cli=isolated, status=1)
    failed, complete = summary(root)["comparisons"]
    assert failed["states"] == ["completed", "failed"] and failed["status"] == "missing"
    assert failed["first_count_difference"] is None and failed["first_frame_difference"] is None
    assert complete["status"] == "complete" and complete["first_count_difference"] == 25
    assert "Missing pair" in (root / "reports/summary.md").read_text()
    rows = exports(root)
    assert all(not row["value"] for row in rows if row["state"] == "failed")
    assert sum(row["comparison_status"] == "missing" for row in rows) == 2


if not __debug__:
    raise RuntimeError("tests require assertions enabled")
with tempfile.TemporaryDirectory() as directory:
    scratch = Path(directory)
    comparisons(scratch)
    retention(scratch)
    preflight_and_failure(scratch)
