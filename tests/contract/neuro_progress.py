"""Offline rejection controls for the frozen NeuroLab progress review."""

import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
import neuro_progress as audit


def reject(check, data, edit):
    bad = deepcopy(data)
    edit(bad)
    try:
        check(bad)
    except ValueError:
        return
    raise AssertionError("corruption accepted")


rows = audit.read(audit.TRACK)
graph = audit.graph(rows)
assert len(graph["CAP03"]) == 92 and len(graph["CELL08"]) == 13
assert len(graph["RED02"]) == 23 and "RED01" in graph["RED02"]
assert "RED01" not in graph["CELL08"]
for edit in (
    lambda r: r.pop(),
    lambda r: r[0].update(id=r[1]["id"]),
    lambda r: r[0].update(requires="CORE02"),
    lambda r: r[0].update(status="Verified"),
    lambda r: r[0].update(evidence="missing.md"),
    lambda r: r[0].update(evidence="../missing.md"),
    lambda r: r[0].update(profile="analysis"),
    lambda r: r[1].update(requires=""),
):
    reject(audit.graph, rows, edit)
receipt = json.loads(audit.RECEIPT.read_bytes())
audit.verify_receipt(receipt)
for edit in (
    lambda r: r["point"]["placement"].update(fallback=True),
    lambda r: r["point"]["probe"].update(library_sha256="0" * 64),
    lambda r: r["apple_e02"]["required"].pop("metal/cpu/H1"),
    lambda r: r["ctest"]["passed"].pop(),
    lambda r: r["baseline"]["life"].update(traces_sha256="0" * 64),
):
    reject(audit.verify_receipt, receipt, edit)
