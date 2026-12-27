"""Post-run audit of first level-three bonds in positive compartment histories."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.compartments import identity, verify
from engines.chemistry.compartments import GATES, layers, tile
from runtime.plan import digest, require


def trace(row):
    head = None
    confirmed = {}
    born = {}
    for tick, layer, _ in layers(*row["key"]):
        head = digest([head, tick, layer])
        candidates = {}
        for event in layer["events"]:
            op = event["key"][1]
            if op == "shuffle":
                continue
            for write in event["writes"]:
                cell = write["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                if entity in event["births"]:
                    rank = 0
                    inputs = []
                    if op == "bond":
                        for src in event["reads"]:
                            parent = born[src["entity"]]
                            inputs.append((parent["name"], parent["tile"], tile(src["site"])))
                        ranks = [
                            confirmed[k]["level"] for k in {p[0] for p in inputs} if k in confirmed
                        ]
                        rank = max(ranks, default=0)
                        rank += int(ranks.count(rank) == 2)
                    born[entity] = {
                        "tick": tick,
                        "tile": tile(cell["site"]),
                        "name": "".join(a[0] for a in cell["atoms"]),
                        "level": rank,
                        "inputs": inputs,
                    }
                obj = born[entity]
                if obj["tick"] + 2 == tick and obj["name"] not in confirmed:
                    candidates.setdefault(obj["name"], []).append(obj)
        for name, group in candidates.items():
            confirmed[name] = min(group, key=lambda obj: obj["level"])
    require(row["head"] == head, "history mismatch")
    first = min(obj["tick"] + 2 for obj in confirmed.values() if obj["level"] >= 3)
    require(first == row["first"], "confirmation mismatch")
    results = []
    for obj in confirmed.values():
        if obj["level"] != 3 or obj["tick"] + 2 != first:
            continue
        a, b = obj["inputs"]
        require(
            a[0] != b[0]
            and a[0] + b[0] == obj["name"]
            and all(
                confirmed[p[0]]["level"] == 2 and confirmed[p[0]]["tick"] + 2 < obj["tick"]
                for p in (a, b)
            ),
            "bad precursor",
        )
        results.append(
            {
                "key": row["key"],
                "bond_tick": obj["tick"],
                "parents": [a, b],
                "cross": a[2] != b[2],
                "different_birth_tiles": a[1] != b[1],
            }
        )
    return results


if __name__ == "__main__":
    path = ROOT / "benchmarks/receipts/compartments-s03.json"
    verify(path)
    data = json.loads(path.read_bytes())
    require(all(data[k] == v for k, v in identity().items()), "source mismatch")
    for row in data["rows"]:
        if row["key"][1] in GATES and row["success"]:
            for witness in trace(row):
                print(json.dumps(witness), flush=True)
