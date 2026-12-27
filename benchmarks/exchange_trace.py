"""Post-run replay of positive S04 histories to distinguish inheritance from integration."""

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.exchange import identity, verify
from engines.chemistry.exchange import layers
from runtime.plan import digest, require


def trace(row, timeline=None):
    head = None
    born = {}
    confirmed = {}
    counts = Counter()
    first = None
    for tick, layer in layers(*row["key"]):
        head = digest([head, tick, layer])
        candidates = {}
        current = []
        for event in layer["events"]:
            op = event["key"][1]
            if op in ("shuffle", "exchange"):
                continue
            for write in event["writes"]:
                cell = write["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                if entity in event["births"]:
                    ranks = []
                    if op == "bond":
                        names = {born[k][0] for k in event["deaths"]}
                        ranks = [confirmed[n] for n in names if n in confirmed]
                    top = max(ranks, default=0)
                    rank = top + int(ranks.count(top) > 1)
                    name = "".join(x[0] for x in cell["atoms"])
                    born[entity] = (name, tick, rank, top)
                name, start, rank, top = born[entity]
                current.append(name)
                if tick == start + 2 and name not in confirmed:
                    candidates.setdefault(name, []).append((rank, top))
        for name, options in candidates.items():
            rank = min(r for r, _ in options)
            confirmed[name] = rank
            if rank == 3:
                if first is None:
                    first = tick
                sources = {top for r, top in options if r == rank}
                counts[
                    "direct" if sources == {2} else "inherited" if sources == {3} else "mixed"
                ] += 1
        live = [n for n in current if confirmed.get(n) == 3]
        if timeline is not None:
            timeline.append(live)
        counts["peak"] = max(counts["peak"], len(live))
        if tick < 384:
            counts["present"] += bool(live)
            counts["distinct"] += len(set(live)) > 1
    require(head == row["head"] and first == row["first"], "trace mismatch")
    require(
        counts["present"] == row["higher_present"]
        and counts["distinct"] == row["higher_distinct"]
        and sum(r == 3 for r in confirmed.values()) == row["level_three_types"],
        "census mismatch",
    )
    return {"key": row["key"], **counts}


if __name__ == "__main__":
    path = ROOT / "benchmarks/receipts/exchange-s04.json"
    verify(path)
    data = json.loads(path.read_bytes())
    require(all(data[k] == v for k, v in identity().items()), "source mismatch")
    with ProcessPoolExecutor(max_workers=2) as pool:
        for result in pool.map(trace, [r for r in data["rows"] if r["success"]]):
            print(json.dumps(result), flush=True)
