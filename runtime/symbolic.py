"""Symbolic CLI and project adapter. Only publish complete, replayable reports."""

import json
import sys
from pathlib import Path

from engines.symbolic.reducer import reduce

from .plan import read, require, unique
from .publication import publish_report


def load(path):
    try:
        value = json.loads(read(path), object_pairs_hook=unique)
        require(isinstance(value, dict), "Expected symbolic JSON object")
        return value
    except RecursionError as exc:
        raise ValueError("Symbolic input nested too deeply") from exc


def run(source, previous=None, binary=None, backend="cpu"):
    doc = load(source)
    prior = load(previous) if previous else None
    if prior is not None:
        # Placement describes a particular invocation. The complete scientific
        # report, including interrupted work and pending proposals, is replayed.
        prior.pop("placement", None)
    if backend == "cpu":
        return reduce(doc, prior)
    from engines.symbolic.device import execute

    require(backend in ("metal", "cuda", "rocm"), "Unknown symbolic backend")
    return execute(doc, prior, binary / f"biosphere-symbolic-{backend}", backend)


def publish(action, out, source):
    publish_report(action, out, run(source), "Symbolic")


if __name__ == "__main__":
    publish(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
