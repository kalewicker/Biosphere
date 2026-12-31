"""Offline checks for the SUB16 process tree evidence. No sampler dependency."""

import json
import sys
from copy import deepcopy
from pathlib import Path

benchmarks = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(benchmarks))
import family_memory as memory

receipts = benchmarks / "receipts"


def reject(report):
    try:
        memory.verify(report, digest, backend)
    except ValueError:
        return
    raise AssertionError("invalid memory evidence accepted")


for backend, source in (
    ("cpu", "families-cost-cpu-arm64.json"),
    ("metal", "families-metal-m1-pro.json"),
):
    digest, cases = memory.reference(receipts / source, backend)
    report = json.loads((receipts / f"families-rss-{backend}-m1-pro.json").read_bytes())
    memory.verify(report, digest, backend)
    assert report["build"]["build_type"] == "Release"
    assert report["build"]["processor"] == "arm64"
    if backend == "metal":
        assert (
            report["programs_sha256"]
            == json.loads((receipts / source).read_bytes())["programs_sha256"]
        )
    reject({**report, "reference_sha256": "0" * 64})
    reject({**report, "limit_bytes": memory.LIMIT + 1})
    reject({**report, "status": "failed"})
    reject({**report, "cases": dict(list(report["cases"].items())[:-1])})
    invalid = deepcopy(report)
    invalid["cases"]["SUB12"].pop()
    reject(invalid)
    for change in (
        {"samples": 1},
        {"descendants_peak_bytes": 0},
        {"max_processes": 1},
        {"tree_peak_bytes": 1},
        {"largest_gap_ns": 10**15},
        {"samples": True},
    ):
        invalid = deepcopy(report)
        invalid["cases"]["SUB03"][1].update(change)
        reject(invalid)
    boundary = deepcopy(report)
    row = boundary["cases"]["SUB01"][0]
    row.update(tree_peak_bytes=memory.LIMIT, root_peak_bytes=memory.LIMIT - 1)
    memory.verify(boundary, digest, backend)
    row["tree_peak_bytes"] += 1
    reject(boundary)
