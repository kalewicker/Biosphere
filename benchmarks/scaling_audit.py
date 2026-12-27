"""Post-registration diagnostic. Count opportunities for level three during S01 replay."""

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.scaling import CLOCKS, verify
from engines.chemistry import world
from runtime.plan import digest, require

RECEIPT = ROOT / "benchmarks/receipts/scaling-s01.json"


def kind(cell):
    return "".join(atom[0] for atom in cell["atoms"])


def audit(row):
    seed, side, mix = row["key"]
    levels = {}
    births = {}
    head = None
    stats = Counter()
    baseline = set()
    for tick, layer in world.scaling_layers(seed, side, mix):
        head = digest([head, tick, layer])
        present = {}
        eligible = {}
        matches = []
        for event in layer["events"]:
            op = event["key"][1]
            if op == "shuffle":
                continue
            if tick:
                a, b = map(kind, event["reads"])
                left, right = levels.get(a, 0), levels.get(b, 0)
                for src in event["reads"]:
                    if levels.get(kind(src)) == 2:
                        present[src["site"]] = kind(src)
                if a != b and left == right == 2:
                    matches.append(op)
            for w in event["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if entity is None:
                    continue
                name = kind(cell)
                if not tick:
                    baseline.add(name)
                if entity in event["births"]:
                    rank = 0
                    if op == "bond":
                        rank = max(left, right) + int(
                            a != b and left == right and a in levels and b in levels
                        )
                    births[entity] = (tick, rank)
                born, rank = births[entity]
                if tick == born + 2:
                    eligible[name] = min(rank, eligible.get(name, rank))
                    stats["level3_survivors"] += int(rank == 3)
        for name, rank in eligible.items():
            levels.setdefault(name, rank)
        if tick:
            stats["transitions"] += 1
            stats["one_or_more"] += bool(present)
            stats["distinct"] += len(set(present.values())) >= 2
            adjacent = False
            for i, k in present.items():
                y, x = divmod(i, side)
                for j in (side * y + (x + 1) % side, side * ((y + 1) % side) + x):
                    adjacent |= j in present and present[j] != k
            stats["neighbors"] += adjacent
            stats["matched"] += bool(matches)
            stats["eligible_bonds"] += matches.count("bond")
        if tick in CLOCKS:
            sample = row["readings"][CLOCKS.index(tick)]
            require(
                sample["depth"] == max(levels.values())
                and sample["novelty"] == len(levels.keys() - baseline),
                "independent depth or novelty mismatch",
            )
    require(row["head"] == head, "event mismatch")
    return dict(stats)


def main():
    data = json.loads(RECEIPT.read_bytes())
    verify(RECEIPT, False)
    totals = {"local": Counter(), "shuffled": Counter()}
    rows = [r for r in data["rows"] if r["key"][1] == 16]
    with ProcessPoolExecutor(max_workers=4) as pool:
        for row, stats in zip(rows, pool.map(audit, rows), strict=True):
            totals["shuffled" if row["key"][2] else "local"].update(stats)
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
