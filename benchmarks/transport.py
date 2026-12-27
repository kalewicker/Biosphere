"""S02-001 runner. Keep the complete design and all attempts in an append-only journal."""

import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.scaling import schedule
from benchmarks.transport_analysis import COUNTS, KEYS, summarize
from engines.chemistry.transport import SIDE, STEPS, layers
from runtime.chemistry import check_detector
from runtime.plan import digest, encode, file_id, require
from science.measurements.construction import measure


def identity():
    files = (
        "protocols/transport-s02.md",
        "benchmarks/transport.py",
        "benchmarks/transport_analysis.py",
        "benchmarks/scaling.py",
        "benchmarks/scaling_analysis.py",
        "engines/chemistry/world.py",
        "engines/chemistry/transport.py",
        "runtime/chemistry.py",
        "science/measurements/construction.py",
    )
    return {
        "protocol": "59a04ac0a2e6a70157d991ae2fe0197130d73fe2",
        "inputs": {name: file_id(ROOT / name) for name in files},
    }


def encounters(previous, pairs, stats, products, tick):
    """Before the reaction census, after transport. Count clocks separately from pairs."""
    stats["one"] += bool(previous)
    stats["distinct"] += len(set(previous.values())) > 1
    adjacent = False
    for pos, name in previous.items():
        y, x = divmod(pos, SIDE)
        for other in (SIDE * y + (x + 1) % SIDE, SIDE * ((y + 1) % SIDE) + x):
            if other in previous and previous[other] != name:
                adjacent = True
    stats["adjacent"] += adjacent
    for a, b, event in pairs:
        if a == b:
            continue
        stats["matched"] += 1
        stats["compatible"] += a[-1] != b[0]
        if event["key"][1] == "bond":
            stats["products"] += 1
            products.append((event["births"][0], tick))


def trajectory(key):
    seed, arm = key
    frames = []
    ledger = []
    prior = {}
    births = {}
    levels = {}
    products = []
    counts = Counter()
    head = None
    for tick, layer, flux in layers(seed, arm):
        head = digest([head, tick, layer])
        if tick == 0:
            initial = head
        ledger.append(layer["ledger"])
        present = {}
        pairs = []
        nodes = []
        active = {}
        eligible = {}
        for e in layer["events"]:
            op = e["key"][1]
            if op in ("shuffle", "heat", "move"):
                continue
            parents = [prior[k] for k in e["deaths"]]
            if tick:
                for src in e["reads"]:
                    if src["entity"]:
                        name = prior[src["entity"]]["type"]
                        if levels.get(name) == 2:
                            present[src["site"]] = name
                a, b = e["reads"]
                if a["site"] in present and b["site"] in present:
                    pairs.append((present[a["site"]], present[b["site"]], e))
            for w in e["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                kind = "".join(a[0] for a in cell["atoms"])
                if entity in e["births"]:
                    links = [p["id"] for p in parents]
                    rank = 0
                    if op == "bond":
                        x, y = (p["type"] for p in parents)
                        rank = max(levels.get(x, 0), levels.get(y, 0))
                        if x != y and x in levels and levels[x] == levels.get(y):
                            rank += 1
                    births[entity] = (tick, rank)
                else:
                    links = [prior[entity]["id"]]
                born, rank = births[entity]
                if tick == born + 2:
                    eligible[kind] = min(eligible.get(kind, rank), rank)
                node = {
                    "id": f"{tick}/{cell['site']}",
                    "entity": entity,
                    "type": kind,
                    "links": links,
                    "parts": links if op == "bond" else [],
                }
                nodes.append(node)
                active[entity] = node
        if tick:
            encounters(present, pairs, counts, products, tick)
        for kind, rank in eligible.items():
            levels.setdefault(kind, rank)
        frames.append((tick, nodes))
        prior = active
    result = measure(frames, 2)
    check_detector(frames, ledger, result, 2)
    confirmed = {k: v["confirmation"] for k, v in result["types"].items() if v["confirmation"]}
    require(
        levels == {k: v["level"] for k, v in confirmed.items()} and len(frames) == STEPS + 1,
        "detector mismatch",
    )
    last = {n["entity"]: t for t, nodes in frames for n in nodes}
    for entity, t in products:
        counts["survived"] += last[entity] >= t + 2
        counts["censored"] += last[entity] == STEPS < t + 2
    first = min((v["tick"] for v in confirmed.values() if v["level"] >= 3), default=None)
    counts.update(flux)
    return {
        "key": list(key),
        "initial": initial,
        "head": head,
        "first": first,
        "success": int(first is not None),
        "depth": max(levels.values()),
        "novelty": result["persistent_novelty"],
        "final_bonds": ledger[-1]["bonds"],
        **{k: counts[k] for k in COUNTS},
    }


def run(folder):
    folder.mkdir()
    scope = identity()
    with (folder / "journal.jsonl").open("x") as log:

        def append(row):
            log.write(encode(row) + "\n")
            log.flush()
            os.fsync(log.fileno())

        append({"state": "registered", "keys": KEYS, **scope})
        with ProcessPoolExecutor(max_workers=4) as pool:
            rows = schedule(pool, KEYS, append, monotonic() + 1200, trajectory)
        require(scope == identity(), "changed source")
        payload = {**scope, "rows": rows, "summary": summarize(rows)}
        payload["digest"] = digest(payload)
        with (folder / "receipt.json").open("x") as f:
            f.write(encode(payload) + "\n")
        append({"state": "closed", "digest": payload["digest"]})
    print("Completed", len(rows), "trajectories", payload["digest"])


def verify(path, replay=False):
    data = json.loads(path.read_bytes())
    require(data.pop("digest") == digest(data), "receipt digest mismatch")
    require(data["summary"] == summarize(data["rows"]), "analysis mismatch")
    if replay:
        require(all(data[k] == v for k, v in identity().items()), "replay source mismatch")
        with ProcessPoolExecutor(max_workers=4) as pool:
            for actual, saved in zip(pool.map(trajectory, KEYS), data["rows"], strict=True):
                require(actual == saved, f"trajectory mismatch {actual['key']}")
    print("Verified", len(data["rows"]), "trajectories" if replay else "receipt rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify", "replay"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        run(args.path)
    else:
        verify(args.path, args.action == "replay")
