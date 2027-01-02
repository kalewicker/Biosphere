"""Check the 0ec77c1 audit snapshot and optionally annotate a fresh private ledger."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACK = ROOT / "docs/neuro/progress.csv"
RECEIPT = ROOT / "benchmarks/receipts/neuro-progress-0ec77c1.json"
GRAPH = "126a765fc412f8e7852606963eb45bacc6690011adc54a2b2ff8d93a00fbdcaa"
STATUS = {
    "Implemented": "Demonstrated",
    "Active": "Partial",
    "Blocked": "Partial",
    "Planned": "Related Gap",
}
KEYS = ("id", "gate", "profile", "requires")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    with path.open(newline="", encoding="utf-8-sig") as src:
        return list(csv.DictReader(src))


def graph(rows):
    by = {r["id"]: r for r in rows}
    check(len(rows) == len(by) == 109, "missing or duplicate ID")
    ancestors = {}

    def visit(key, stack):
        check(key not in stack, f"cycle at {key}")
        if key in ancestors:
            return ancestors[key]
        found = set()
        for dep in filter(None, by[key]["requires"].split(",")):
            check(
                dep in by and by[dep]["gate"] <= by[key]["gate"],
                f"{key} prerequisite {dep}",
            )
            found.add(dep)
            found.update(visit(dep, stack | {key}))
        ancestors[key] = found
        return found

    for key, row in by.items():
        visit(key, set())
        check(
            row["coverage"] in STATUS.get(row["status"], "").split(),
            f"{key} unsupported status",
        )
        check(
            row["finding"].strip() and row["remaining_check"].strip(),
            f"{key} incomplete review",
        )
        paths = row["evidence"].split()
        check(
            paths and (paths == ["-"]) == (row["coverage"] == "Gap"), f"{key} evidence"
        )
        for path in paths:
            if path != "-":
                file = (ROOT / path).resolve()
                check(ROOT in file.parents and file.is_file(), f"{key} missing {path}")
    structure = [[r[k] for k in KEYS] for r in rows]
    check(
        hashlib.sha256(json.dumps(structure).encode()).hexdigest() == GRAPH,
        "frozen graph drift",
    )
    return ancestors


def verify_receipt(receipt):
    tests = receipt["ctest"]
    inherited = read(ROOT / "docs/neuro/audit.csv")
    names = {r["ctest"] for r in inherited} - {"-"}
    check(
        len(inherited) == 127 and len(names) == 103 and names <= set(tests["passed"]),
        "legacy selection",
    )
    check(
        tests["failed"] == tests["skipped"] == 0
        and len(set(tests["passed"]))
        == len(tests["passed"])
        == tests["selected"]
        == 118,
        "CTest results",
    )
    check(
        len(set(tests["hardware"])) == 8
        and set(tests["hardware"]) <= set(tests["passed"]),
        "hardware tests",
    )
    old = json.loads((RECEIPT.parent / "neuro-r00-3fc39ff.json").read_bytes())
    baseline = receipt["baseline"]
    for k in ("cpu", "metal"):
        check(baseline[k] == old[k], f"{k} sparse rate drift")
    check(
        baseline["life"]["traces_sha256"] == old["life"]["traces_sha256"], "Life drift"
    )
    apple = receipt["apple_e02"]
    providers = ("cpu", "metal")
    check(
        apple["required"]
        == {
            f"{a}/{b}/{w}": "passed"
            for a in providers
            for b in providers
            for w in ("L1", "F1", "H1")
        }
        and len(set(apple["deferred"])) == 36,
        "E02 routes",
    )
    for role in ("probe", "placement"):
        p = receipt["point"][role]
        check(
            p["library_sha256"] == receipt["installed_sha256"]["point.metallib"]
            and p["fallback"] is False
            and p["dispatches"] > 0,
            "Metal provenance",
        )


def package(root, rows, pin):
    scope = (root / "tracking/scope.json").read_bytes()
    check(hashlib.sha256(scope).hexdigest() == pin, "scope digest")
    items = json.loads(scope)
    ledger = read(root / "tracking/features.csv")
    check(len({i["spec"] for i in items}) == 12, "supplements")
    for item, source, row in zip(items, ledger, rows, strict=True):
        key = item["id"]
        for k, v in item.items():
            check(
                source[k] == (",".join(v) if k == "requires" else v),
                f"{key} source {k}",
            )
        check(all(row[k] == source[k] for k in KEYS), f"{key} audit mismatch")
        spec = (root / item["spec"]).read_text()
        matches = [line for line in spec.splitlines() if line.startswith(f"| {key} |")]
        check(
            len(matches) == 1 and item["acceptance"] in matches[0],
            f"{key} supplement mismatch",
        )
        check(
            source["status"] == "Planned"
            and not any(source[k] for k in ("owner", "receipt", "notes")),
            f"{key} source already annotated",
        )
        source.update(
            status=row["status"],
            owner="Codex",
            notes=f"{row['coverage']} — {row['finding']}. {row['remaining_check']} Evidence: {row['evidence']}",
        )
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    rows = read(TRACK)
    ancestors = graph(rows)
    receipt = json.loads(RECEIPT.read_bytes())
    verify_receipt(receipt)
    if args.package:
        ledger = package(args.package, rows, receipt["scope_sha256"])
        if args.export:
            path = args.export.resolve()
            check(
                (ROOT / "build").resolve() in path.parents,
                "private output must stay under build",
            )
            with path.open("x", newline="") as dest:
                writer = csv.DictWriter(dest, fieldnames=ledger[0])
                writer.writeheader()
                writer.writerows(ledger)
        print("Scope, source ledger and 12 supplements agree.")
    elif args.export:
        parser.error("--export requires --package")
    print(Counter(r["status"] for r in rows))
    for gate in sorted({r["gate"] for r in rows}):
        group = [r for r in rows if r["gate"] == gate]
        print(gate, len(group), dict(Counter(r["coverage"] for r in group)))
    for target in ("CELL08", "SYN07", "RED02", "CAP03"):
        closure = ancestors[target]
        print(
            target,
            len(closure),
            "prerequisites",
            dict(Counter(r["coverage"] for r in rows if r["id"] in closure)),
        )
    print(
        "Outside CAP03 ancestry:",
        sorted(set(ancestors) - ancestors["CAP03"] - {"CAP03"}),
    )
    print("No independent verification credited. All release gates remain open.")


if __name__ == "__main__":
    main()
