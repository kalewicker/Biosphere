"""Compare threaded ordered rewrites and checkpoint continuation to scalar execution."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
EX = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0):
    p = subprocess.run([CLI, *args], capture_output=True, timeout=30, check=False)
    assert p.returncode == code, (args, p.returncode, p.stderr)
    return p.stderr if code else p.stdout


def read(path):
    return json.loads(path.read_bytes())


def inspect(root, threads, code=0):
    report = root / "reports/summary.json"
    original = report.read_bytes()
    doc = read(report)
    (trace,) = doc["hypergraph"]
    placement = doc["placement"]
    attempt = root / trace.pop("path")
    for source in (placement, placement["candidates"][0], read(attempt / "input.json")):
        assert source.get("cpu_threads") == threads
    assert trace["placement"].pop("cpu_threads", None) == threads
    output = attempt / "output"
    decisions = [read(output / f"{r['batch']}.matches.json") for r in trace["decisions"]]
    checkpoints = []
    for tick in trace["checkpoints"]:
        entry = read(output / f"{tick}.manifest.json")
        checkpoints.append(((output / f"{tick}.hg").read_bytes(), entry.get("birth_ids")))
    call("reindex", root, code=code)
    assert report.read_bytes() == original
    return trace, decisions, checkpoints


with TemporaryDirectory() as tmp:
    base = Path(tmp)
    recipe = base / "study.yaml"
    for name in ("hypergraph", "growth", "chain", "exhausted"):
        growth = name in ("growth", "exhausted")
        source = EX / ("growth.yaml" if growth else "hypergraph.yaml")
        doc = json.loads(call("plan", source))["recipe"]
        if name == "chain":
            # Uneven rows, conflicts across partition boundaries and an
            # unmatched endpoint. Input order must not affect arbitration.
            doc["model"]["initial"]["edges"] = [
                {"id": i + 1, "nodes": [2 * i, 2 * i + 1, 2 * i + 2]} for i in reversed(range(127))
            ]
        if name == "exhausted":
            doc["model"]["initial"]["edges"][0]["id"] = 2**32 - 3
        doc["execution"]["stop"]["at"] = 6
        code = int(growth)
        for count in (None, 1, 3, 32):
            if count:
                doc["execution"]["cpu_threads"] = count
            recipe.write_text(json.dumps(doc))
            root = base / f"{name}-{count}"
            pin = json.loads(call("plan", recipe))["placement"]
            call("run", recipe, root, "--placement-lock", json.dumps(pin), code=code)
            result = inspect(root, count, code)
            if count is None:
                reference = result
                if name == "chain":
                    assert len(result[1][0]["accepted"]) == 63
                    assert len(result[1][0]["rejected"]) == 63
                if name == "exhausted":
                    assert result[0]["stop_reason"] == "id_exhaustion"
                if name == "growth":
                    assert result[0]["stop_reason"] == "edge_capacity"
                    assert len(result[2][-1][1]) == 16
            assert result == reference
            if name == "exhausted":
                continue
            child = base / f"{name}-{count}-child"
            args = ["4", child, "--edge-cap", "64"] if growth else ["1", child]
            call("restore", root, *args)
            replay = inspect(child, count)
            if count is None:
                continuation = replay
            assert replay == continuation
            if growth:
                assert replay[2][0] == result[2][-1] and len(replay[2][-1][1]) == 64

        # Even a stopped worker must prove the pinned execution width.
        attempt = next(root.glob("runs/*/attempts/1"))
        evidence = attempt / "output/evidence.json"
        raw = read(evidence)
        raw["placement"].pop("cpu_threads")
        evidence.write_bytes(json.dumps(raw).encode())
        outcome = read(attempt / "outcome.json")
        outcome["evidence_sha256"] = hashlib.sha256(evidence.read_bytes()).hexdigest()
        (attempt / "outcome.json").write_bytes(json.dumps(outcome).encode())
        assert b"CPU thread receipt mismatch" in call("reindex", root, code=2)
