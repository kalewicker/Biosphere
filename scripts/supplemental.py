"""Validate the supplemental coverage index, optionally against the original ZIP."""

import argparse
import csv
import hashlib
import io
import re
from collections import Counter
from graphlib import TopologicalSorter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
COUNTS = {
    "SYS": 28,
    "UI": 19,
    "REN": 9,
    "SUB": 16,
    "RUL": 9,
    "EVO": 10,
    "MET": 13,
    "DIS": 11,
    "LIB": 6,
    "EXT": 6,
}
STATES = ("Implemented", "Partial", "Hardware", "Gap", "Later")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(rows):
    ids = [r["id"] for r in rows]
    expected = {f"{k}{i:02}" for k, n in COUNTS.items() for i in range(1, n + 1)}
    require(
        len(ids) == len(expected) and set(ids) == expected, "missing, duplicate or unknown feature"
    )
    gates = {r["id"]: r["gate"] for r in rows}
    dependencies = {}
    for row in rows:
        k = row["id"]
        gate = row["gate"]
        state = row["coverage"]
        require(
            state in STATES and row["capability"] and row["follow_up"], k + " incomplete assessment"
        )
        require(
            (gate == "Later") == k.startswith("EXT") == (state == "Later"), k + " extension status"
        )
        require(gate == "Later" or re.fullmatch("M0[0-9]", gate), k + " invalid gate")
        deps = [] if row["requires"] == "-" else row["requires"].split()
        require(
            all(
                d in gates and (gate == "Later" or gates[d] != "Later" and gates[d] <= gate)
                for d in deps
            ),
            k + " invalid prerequisite",
        )
        dependencies[k] = deps
        evidence = row["evidence"]
        if evidence == "-":
            require(state in ("Gap", "Later"), k + " missing evidence")
        else:
            target = (ROOT / evidence).resolve()
            require(target.is_relative_to(ROOT) and target.is_file(), k + " broken evidence path")
    list(TopologicalSorter(dependencies).static_order())


def compare(rows, path):
    with ZipFile(path) as bundle:
        raw = bundle.read("feature_register.csv")
        require(
            hashlib.sha256(raw).hexdigest()
            == "40bf72952f5c1d5a93bb3e3875390d6ed63e38eaddb6e6166a0f5fbdf5877eb3",
            "source register differs from reviewed revision",
        )
        original = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
        for row, ref in zip(rows, original, strict=True):
            require(
                (row["id"], row["capability"], row["gate"], row["requires"])
                == (ref["ID"], ref["Capability"], ref["Gate"], ref["Requires"].replace(", ", " ")),
                row["id"] + " source mismatch",
            )
        for name, local in (
            ("study.yaml", "examples/life.yaml"),
            ("reference.py", "tests/fixtures/reference.py"),
            ("expected.json", "tests/fixtures/expected.json"),
        ):
            require(
                bundle.read("fixtures/" + name) == (ROOT / local).read_bytes(),
                name + " fixture mismatch",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    with (ROOT / "docs/supplemental.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    validate(rows)
    if args.bundle:
        compare(rows, args.bundle)
    print("Group", *STATES, "Total")
    for group in [*COUNTS, *(f"M0{i}" for i in range(10)), "Required"]:
        counts = Counter(
            r["coverage"]
            for r in rows
            if r["id"].startswith(group)
            or r["gate"] == group
            or (group == "Required" and r["gate"] != "Later")
        )
        print(group, *(counts[s] for s in STATES), sum(counts.values()))
