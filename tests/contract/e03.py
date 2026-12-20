"""Kill a real H2 worker at each side of the batch-five manifest commit."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile

CLI, WRITER, RECEIPT = map(Path, sys.argv[1:])
GROWTH = Path(__file__).resolve().parents[2] / "examples/growth.yaml"


def call(*args, code=0, phase=None):
    proc = subprocess.run([fault_cli if phase else CLI, *map(str, args)],
                          env=dict(os.environ, E03_PHASE=phase or ""),
                          capture_output=True, text=True, timeout=40)
    assert proc.returncode == code, (args, proc.stdout, proc.stderr)
    return proc.stderr


def summary(root):
    return json.loads((root / "reports/summary.json").read_text())


def output(root):
    return root / summary(root)["attempts"][0]["path"] / "output"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recover(parent, name, expected):
    child = tmp / name
    call("restore", parent, "latest", child)
    log = summary(child)
    ref = log["restore"]
    assert ref["selection"] == "latest" and ref["tick"] == expected
    assert ref["manifest_sha256"] == sha(output(parent) / f"{expected}.manifest.json")
    assert ref["parent"] == summary(parent)["campaign_id"]
    assert ref["parent_attempt"] == summary(parent)["attempts"][0]["attempt_id"]
    state = log["hypergraph"][0]
    assert state["start"] == expected and state["committed_batches"] == 5-expected
    assert state["live_counts"] == ([16, 32] if expected == 4 else [32])
    assert (output(child) / "5.hg").read_bytes() == result
    return state["start"]


with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    fault_cli = tmp / "biosphere"
    shutil.copy2(CLI, fault_cli)
    shutil.copy2(WRITER, tmp / "biosphere-hypergraph")
    parent, clean = tmp / "parent", tmp / "clean"
    call("run", GROWTH, parent, code=1)
    capped = summary(parent)["hypergraph"][0]
    assert capped["stop_reason"] == "edge_capacity" and capped["live_counts"] == [1, 2, 4, 8, 16]
    call("restore", parent, "latest", clean, "--edge-cap", 40)
    assert summary(clean)["hypergraph"][0]["live_counts"] == [16, 32]
    result = (output(clean) / "5.hg").read_bytes()
    receipt = dict(test="E03", backend="cpu", parent_cap=20, child_cap=40,
                   parent_counts=capped["live_counts"], child_sha256=hashlib.sha256(result).hexdigest(),
                   writer_sha256=sha(WRITER), cases=[])
    for phase, expected in [("before", 4), ("after", 5)]:
        root = tmp / phase
        call("restore", parent, 4, root, "--edge-cap", 40, code=1, phase=phase)
        attempt = summary(root)["attempts"][0]
        assert attempt["reason"] == "worker_signal" and attempt["code"] == signal.SIGKILL
        assert not attempt["selected"] and summary(root)["failed"] == 1
        out = output(root)
        assert not (out / "evidence.json").exists() and not (out / "result.json").exists()
        assert (out / "5.hg").read_bytes() == result
        manifest = out / "5.manifest.json"
        staged = out / "5.manifest.json.tmp"
        assert manifest.exists() == (phase == "after") and staged.exists() == (phase == "before")
        entry = json.loads((manifest if manifest.exists() else staged).read_text())
        assert entry["sha256"] == sha(out / "5.hg") and entry["bytes"] == len(result)
        original = {p: sha(p) for p in out.iterdir()}
        for path in root.glob("catalog.sqlite*"):
            path.unlink()
        selected = recover(root, phase + "-recovered", expected)
        call("reindex", root, code=1)
        with sqlite3.connect(root / "catalog.sqlite") as db:
            rows = db.execute("SELECT batch,manifest_sha256 FROM checkpoints ORDER BY batch").fetchall()
            assert rows == [(i, sha(out / f"{i}.manifest.json")) for i in range(4, expected+1)]
        assert summary(root)["attempts"][0] == attempt
        assert {p: sha(p) for p in out.iterdir()} == original
        receipt["cases"].append(dict(kill="SIGKILL", phase=phase, selected=selected,
                                     indexed=[i for i, _ in rows]))
    # An interrupted coordinator may leave the attempt open with no outcome or catalog.
    pending = tmp / "pending"
    shutil.copytree(root, pending)
    (output(pending).parent / "outcome.json").unlink()
    call("reindex", pending, code=1)
    assert summary(pending)["pending"] == 1
    recover(pending, "pending-recovered", 5)
    assert not (output(pending).parent / "outcome.json").exists()

    # Exercise invalid generations on disposable copies, preserving both fault runs.
    damaged = tmp / "damaged"
    shutil.copytree(root, damaged)
    out = output(damaged)
    (out / "5.manifest.json").write_text("{")
    recover(damaged, "truncated", 4)
    shutil.copyfile(output(clean) / "5.manifest.json", out / "5.manifest.json")
    recover(damaged, "wrong-attempt", 4)
    shutil.copyfile(manifest, out / "5.manifest.json")
    (out / "5.hg").write_bytes(result[:-1] + bytes([result[-1] ^ 1]))
    recover(damaged, "bit-flip", 4)
    (out / "5.hg").write_bytes(result[:-1])
    recover(damaged, "short", 4)
    (out / "4.manifest.json").unlink()
    assert "no valid committed" in call("restore", damaged, "latest", tmp / "missing", code=2)
    assert not (tmp / "missing").exists()
    # A specific batch request must never silently fall back to an earlier batch.
    (output(clean) / "5.manifest.json").unlink()
    assert "invalid requested" in call("restore", clean, 5, tmp / "explicit", code=2)
    assert not (tmp / "explicit").exists()
    RECEIPT.write_text(json.dumps(receipt, indent=2, sort_keys=True)+"\n")
