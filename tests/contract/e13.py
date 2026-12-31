"""Rehearse E13, preserve its output, and reject incomplete or contradictory evidence."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import mkdtemp
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "benchmarks"))
import e13
from e13_verify import verify

build = Path(sys.argv[1]).resolve()
backend = sys.argv[2]
folder = Path(mkdtemp(prefix=f"e13-{backend}-", dir=build))
print(f"E13 evidence: {folder}", flush=True)
command = [
    sys.executable,
    "-B",
    root / "benchmarks/e13.py",
    build,
    backend,
    folder / "attempt",
    "--seconds",
    "3",
]
subprocess.run(command, check=True, timeout=150)
receipt = folder / "attempt.json"
journal = folder / "attempt.jsonl"
report = json.loads(receipt.read_bytes())
verify(report, journal)
before = {p.name: p.read_bytes() for p in folder.iterdir()}
duplicate = subprocess.run(command, check=False, capture_output=True, timeout=10)
assert duplicate.returncode == 2 and b"fresh E13 output stem" in duplicate.stderr
assert before == {p.name: p.read_bytes() for p in folder.iterdir()}


def reject(data, log=journal, target="smoke"):
    try:
        verify(data, log, target)
    except ValueError:
        return
    raise AssertionError("invalid E13 evidence accepted")


for target in ("mixed", "day"):
    reject(report, target=target)
for change in (
    {"status": "unfinished"},
    {"status": "failed"},
    {"restored_frames": 19},
    {"requested_seconds": 86400},
    {"release_qualified": True},
    {"journal_sha256": "0" * 64},
):
    reject({**report, **change})
reject({**report, "mixed": {**report["mixed"], "requested_seconds": 259200}})
for section, key in (
    ("mixed", "cycles"),
    ("mixed", "campaigns"),
    ("endurance", "warmup_steps"),
    ("endurance", "measured_steps"),
    ("endurance", "rss_samples"),
):
    altered = deepcopy(report)
    altered[section][key] += 1
    reject(altered)

# Recompute the checksum so a broken invariant must itself cause rejection.
scratch = folder / "tampered.jsonl"
rows = [json.loads(line) for line in journal.read_bytes().splitlines()]


def inconsistent(samples):
    raw = b"".join(json.dumps(r).encode() + b"\n" for r in samples)
    scratch.write_bytes(raw)
    reject({**report, "journal_sha256": hashlib.sha256(raw).hexdigest()}, scratch)


inconsistent(rows[:-1])
inconsistent(rows + [rows[-1]])
inconsistent(rows[:1] + rows[2:])
for index, change in (
    (1, {"elapsed_ns": 0}),
    (1, {"wall_ns": rows[1]["wall_ns"] + 5_000_000_000}),
    (1, {"steps": 65}),
    (1, {"rss_bytes": rows[0]["rss_bytes"] + 32 * 1024**2 + 1}),
    (-1, {"frames_sha256": "0" * 64}),
    (-1, {"cycle": 0}),
):
    altered = deepcopy(rows)
    altered[index].update(change)
    inconsistent(altered)
scratch.unlink()

# An interrupted coordinator must not publish a passed receipt or lose samples.


def interrupt(args, temporary, result):
    assert json.loads(args.output.with_suffix(".json").read_bytes())["status"] == "unfinished"
    result["stage"] = "endurance"
    args.journal.write_bytes(b'{"phase":"life"}\n')
    raise KeyboardInterrupt


with (
    patch.object(e13, "exercise", interrupt),
    patch.object(sys, "argv", ["e13", str(build), backend, str(folder / "interrupt")]),
):
    try:
        e13.main()
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("interruption swallowed")
failed = json.loads((folder / "interrupt.json").read_bytes())
assert failed["stage"] == "endurance" and failed["status"] == "failed"
assert (folder / "interrupt.jsonl").read_bytes() == b'{"phase":"life"}\n'
reject(failed, folder / "interrupt.jsonl")
