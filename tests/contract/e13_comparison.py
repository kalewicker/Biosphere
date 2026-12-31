"""Recompute the mixed workload disposition from both sets of timed blocks."""

import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
from e13_compare import BACKENDS, ENGINES, PILOTS, summarize


def load(name):
    return json.loads((PILOTS / f"e13-{name}.json").read_bytes())


def reject(data):
    try:
        summarize(data)
    except RuntimeError:
        return
    raise AssertionError("invalid E13 timing accepted")


before = load("compare-before-m1-pro")
after = load("compare-after-m1-pro")
assert before["baseline"] == after["baseline"]
assert before["frames"] == after["frames"]
assert before["current"]["flags"] == after["current"]["flags"]
assert [
    k for k, v in before["current"]["binaries"].items() if v != after["current"]["binaries"][k]
] == ["biosphere"]
for receipt in (before, after):
    assert receipt["status"] == "passed" and receipt["stage"] == "complete"
    assert receipt["baseline"]["recipes"] == receipt["current"]["recipes"]
    for arm, pilot in (("baseline", load("metal-m1-pro")), ("current", load("v2-metal-m1-pro"))):
        assert receipt[arm]["binaries"]["biosphere-life-metal"] == pilot["worker_sha256"]
        assert receipt["device"] == pilot["endurance"]["device"]
    frames = [receipt["frames"][f"{b}.{e}"] for b in BACKENDS for e in ENGINES]
    assert (
        hashlib.sha256(json.dumps(frames, sort_keys=True).encode()).hexdigest()
        == load("v2-metal-m1-pro")["mixed_frames_sha256"]
    )
    assert receipt["summary"] == summarize(receipt)
    for key in ("cold", "warmup", "blocks", "command_order"):
        reject({**receipt, key: receipt[key][1:]})
    for key, value in (("command_ns", []), ("elapsed_ns", 1), ("journal_ns", [])):
        altered = deepcopy(receipt)
        altered["blocks"][0][2][key] = value
        reject(altered)
assert before["summary"]["baseline_to_journal"]["spread"]["median"] < -10
assert after["summary"]["baseline_to_journal"]["drops_over_10_percent"] == 0
