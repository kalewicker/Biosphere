"""Plan, advance and independently replay a bounded CPU mesh project."""

import json
import sys
from pathlib import Path

from engines.mesh.solver import Mesh

from .plan import read, require, unique
from .publication import publish_report


def load(path):
    try:
        return Mesh(json.loads(read(path), object_pairs_hook=unique))
    except RecursionError as exc:
        raise ValueError("Mesh input nested too deeply") from exc


def run(source, previous=None):
    mesh = load(source)
    if previous is None:
        return mesh.run()
    require(
        previous.is_file() and previous.stat().st_size <= 16 * 1024 * 1024,
        "Missing or oversized mesh checkpoint",
    )
    try:
        prior = json.loads(previous.read_bytes(), object_pairs_hook=unique)
        require(isinstance(prior, dict), "Expected mesh report")
        return mesh.run(prior)
    except RecursionError as exc:
        raise ValueError("Mesh checkpoint nested too deeply") from exc


if __name__ == "__main__":
    publish_report(sys.argv[1], Path(sys.argv[2]), run(Path(sys.argv[3])), "Mesh")
