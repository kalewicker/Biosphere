#!/usr/bin/env python3
"""Level 1 adapter for a single archived Minimal Universe R01 graph trial."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

EXPECTED = "601a527add858f2ab3c1102bccbfabd41af896f53c279dbcc46cb9b41269d8a7"
CONFIG = b"MU_CONFIG_1\n1 20261024 uniform\n12 64 64\n3\n0 2\n1 0\n2 1\n1\n0 0\n"


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate graph output key")
    return result


def run(job, output):
    params = job["parameters"]
    if (job["protocol"] != 1 or job["seed"] != 20261024 or
            set(params) != {"fixture", "simulator_sha256"} or params["fixture"] != "r01_feedback"):
        raise ValueError("expected R01 feedback fixture with seed 20261024")
    if not os.environ.get("BIOSPHERE_MSRU"):
        raise ValueError("set BIOSPHERE_MSRU to the trusted msru executable")
    binary = Path(os.environ["BIOSPHERE_MSRU"]).resolve(strict=True)
    actual = hashlib.sha256(binary.read_bytes()).hexdigest()
    if actual != params["simulator_sha256"]:
        raise ValueError("msru digest differs from study")
    config = output / "feedback.txt"
    config.write_bytes(CONFIG)
    start = time.monotonic_ns()
    evidence = output / "evidence.json"
    with evidence.open("xb") as stdout:
        proc = subprocess.run([binary, "graph", config], cwd=output, stdout=stdout)
    print(f"msru_sha256={actual} elapsed_ns={time.monotonic_ns()-start} exit={proc.returncode}",
          file=sys.stderr)
    if proc.returncode:
        raise ValueError("msru graph failed")
    if evidence.stat().st_size > 65536:
        raise ValueError("oversized graph output")
    graph = json.loads(evidence.read_bytes(), object_pairs_hook=unique)
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    if hashlib.sha256(canonical.encode()).hexdigest() != EXPECTED:
        raise ValueError("full graph differs from archived R01 trace")
    result = dict(protocol=1, run_id=job["run_id"], attempt_id=job["attempt_id"],
                  value=len(graph["edges"]))
    (output / "result.json").write_text(json.dumps(result) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: minimal_universe.py INPUT_JSON OUTPUT_DIRECTORY")
    try:
        run(json.loads(Path(sys.argv[1]).read_bytes()), Path(sys.argv[2]).resolve())
    except (OSError, KeyError, ValueError, TypeError) as error:
        sys.exit(f"minimal-universe: {error}")
