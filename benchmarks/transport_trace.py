"""Inspect first level-three confirmations from S02 event reads and writes."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.transport import identity, verify
from engines.chemistry.transport import layers
from runtime.plan import digest, require

RECEIPT = ROOT / "benchmarks/receipts/transport-s02.json"


def kind(cell):
    return "".join(atom[0] for atom in cell["atoms"])


def trace(row):
    """Rebuild type confirmations directly, without the observation tracker."""
    confirmed = {}
    births = {}
    head = None
    for tick, layer, _ in layers(*row["key"]):
        head = digest([head, tick, layer])
        candidates = {}
        for event in layer["events"]:
            op = event["key"][1]
            if op in ("shuffle", "move", "heat"):
                continue
            for write in event["writes"]:
                cell = write["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                if entity not in births:
                    require(entity in event["births"], "identity missing birth")
                    parts = []
                    rank = 0
                    if op == "bond":
                        parts = [kind(src) for src in event["reads"]]
                        ranks = [confirmed[p]["level"] for p in set(parts) if p in confirmed]
                        rank = max(ranks, default=0)
                        rank += int(ranks.count(rank) == 2)
                    births[entity] = {
                        "formed": tick,
                        "parts": parts,
                        "level": rank,
                        "entity": entity,
                    }
                record = births[entity]
                name = kind(cell)
                if record["formed"] + 2 == tick and name not in confirmed:
                    candidates.setdefault(name, []).append(record)
        for name, group in candidates.items():
            confirmed[name] = min(group, key=lambda r: (r["level"], r["entity"]))
    require(head == row["head"], "event chain mismatch")
    first = min(r["formed"] + 2 for r in confirmed.values() if r["level"] >= 3)
    require(first == row["first"], "first confirmation mismatch")
    witnesses = {k: v for k, v in confirmed.items() if v["level"] >= 3 and v["formed"] + 2 == first}
    for name in list(witnesses):
        a, b = witnesses[name]["parts"]
        require(a != b and name == a + b, "invalid assembly")
        for part in (a, b):
            precursor = confirmed[part]
            require(
                precursor["level"] == 2 and precursor["formed"] + 2 < first - 2, "late precursor"
            )
            witnesses[part] = precursor
    return {"key": row["key"], "first": first, "types": witnesses}


if __name__ == "__main__":
    verify(RECEIPT)
    data = json.loads(RECEIPT.read_bytes())
    require(all(data[k] == v for k, v in identity().items()), "source mismatch")
    for row in data["rows"]:
        if row["success"]:
            print(json.dumps(trace(row), sort_keys=True))
