"""Private simulator adapter and post-decision scoring for the P9 fixtures."""

import sys
from pathlib import Path

from engines.assembler.world import checkpoint, fork, start

from .autopsy import BRANCH, WINDOWS, diagnose
from .plan import digest, encode, require

EXPECTED = {
    "population": "capacity",
    "decay": "protection",
    "types": "diversity",
    "scheduler": "throughput",
    "timer": "unexplained",
}


def patient(world):
    snapshots = {}
    ledgers = {}

    def request(seed, changes, timing):
        if timing == "parent":
            snapshots[seed] = checkpoint(world, seed, BRANCH)
            events, ledger = start(world, seed)
            ledgers[seed] = digest(ledger)
        elif timing == "fork":
            events, ledger = fork(snapshots[seed], changes)
            if not changes:
                require(digest(ledger) == ledgers[seed], "sham ledger diverged")
        else:
            require(timing == "start", "unknown arm")
            events, _ = start(world, seed, changes)
        return "horizon", events

    return request


def panel():
    cases = {world: diagnose(patient(world)) for world in EXPECTED}
    passed = all(cases[w]["diagnosis"] == expected for w, expected in EXPECTED.items())
    result = {
        "format": "biosphere.autopsy.v1",
        "branch": BRANCH,
        "windows": WINDOWS,
        "passed": passed,
        "cases": cases,
        "expected": EXPECTED,
    }
    result["digest"] = digest(result)
    return result


def execute(export):
    if export and export.exists():
        raise ValueError("export path exists")
    result = panel()
    if not export:
        return result
    with export.open("x") as stream:
        stream.write(encode(result) + "\n")
    return {
        "passed": result["passed"],
        "digest": result["digest"],
        "diagnoses": {w: r["diagnosis"] for w, r in result["cases"].items()},
    }


if __name__ == "__main__":
    command, folder = sys.argv[1:]
    path = Path(folder) / "report.json"
    result = panel()
    data = encode(result) + "\n"
    if command == "run":
        path.parent.mkdir()
        with path.open("x") as f:
            f.write(data)
    else:
        require(command == "verify" and path.read_text() == data, "autopsy replay mismatch")
    print(result["digest"])
    raise SystemExit(int(not result["passed"]))
