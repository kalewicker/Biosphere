"""Symbolic CLI and project adapter. Only publish complete, replayable reports."""

import json
import os
import sys
from pathlib import Path

from engines.symbolic.reducer import reduce

from .plan import encode, read, require, unique


def load(path):
    try:
        value = json.loads(read(path), object_pairs_hook=unique)
        require(isinstance(value, dict), "Expected symbolic JSON object")
        return value
    except RecursionError as exc:
        raise ValueError("Symbolic input nested too deeply") from exc


def run(source, previous=None):
    return reduce(load(source), load(previous) if previous else None)


def publish(action, out, source):
    payload = encode(run(source)) + "\n"
    report = out / "report.json"
    require(not out.is_symlink() and not report.is_symlink(), "Unexpected symbolic output link")
    if action == "verify" or (action == "resume" and report.exists()):
        require(report.read_text() == payload, "Symbolic replay mismatch")
        return
    require(action in ("run", "resume"), "Unknown symbolic operation")
    out.mkdir(exist_ok=action == "resume")
    staging = out / "report.pending"
    if action == "resume":
        staging.unlink(missing_ok=True)
    with staging.open("x") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(staging, report)
    fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


if __name__ == "__main__":
    publish(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
