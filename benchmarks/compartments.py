"""S03-001 runner. Keep the complete design and all attempts in an append-only journal."""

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
from benchmarks.compartment_analysis import KEYS, METRICS, check, summarize
from benchmarks.scaling import schedule
from engines.chemistry.compartments import GATES, STEPS, STOCK, layers, tile
from runtime.chemistry import check_detector
from runtime.plan import digest, encode, file_id, require
from science.measurements.construction import measure


def identity():
    files = (
        "protocols/compartments-s03.md",
        "benchmarks/compartments.py",
        "benchmarks/compartment_analysis.py",
        "benchmarks/scaling.py",
        "benchmarks/scaling_analysis.py",
        "engines/chemistry/world.py",
        "engines/chemistry/transport.py",
        "engines/chemistry/compartments.py",
        "runtime/plan.py",
        "runtime/chemistry.py",
        "science/measurements/construction.py",
    )
    return {
        "protocol": "6ae9c6cb3a7dd779db76776015393879ec5e0ea7",
        "inputs": {name: file_id(ROOT / name) for name in files},
    }


def diagnostics(frames, pairs, confirmed, counts):
    # Use the frozen confirmation clock to exclude all future information.
    onset = {k: v["tick"] for k, v in confirmed.items() if v["level"] == 2}
    positions = [{n["entity"]: tile(n["site"]) for n in nodes} for _, nodes in frames]
    enrolled = set()
    for tick, nodes in frames:
        for n in nodes:
            entity = n["entity"]
            if n["type"] not in onset or onset[n["type"]] > tick or entity in enrolled:
                continue
            enrolled.add(entity)
            counts["enrolled"] += 1
            if tick + 8 > STEPS:
                counts["late"] += 1
            elif entity in positions[tick + 8]:
                counts["alive"] += 1
                counts["resident"] += all(
                    p.get(entity) == positions[tick][entity] for p in positions[tick + 1 : tick + 9]
                )
        if tick == 0:
            continue
        seen = set()
        local = {}
        for a, b, child in pairs[tick]:
            names = []
            for site, kind in (a, b):
                if kind in onset and onset[kind] < tick:
                    seen.add(kind)
                    local.setdefault(tile(site), set()).add(kind)
                    names.append(kind)
            if len(set(names)) == 2:
                counts["matched"] += 1
                require(bool(child) == (names[0][-1] != names[1][0]), "bond mismatch")
                if child:
                    counts["products"] += 1
                    if tick + 2 <= STEPS:
                        counts["survived"] += child in positions[tick + 2]
                    elif child in positions[-1]:
                        counts["censored"] += 1
        counts["distinct"] += len(seen) > 1
        counts["together"] += any(len(s) > 1 for s in local.values())


def trajectory(key):
    seed, arm = key
    frames = []
    ledger = []
    pairs = []
    previous = {}
    head = None
    counts = Counter()
    for tick, layer, flux in layers(seed, arm):
        head = digest([head, tick, layer])
        if tick == 0:
            initial = head
        nodes = []
        current = {}
        selected = []
        for e in layer["events"]:
            op = e["key"][1]
            if op == "shuffle":
                continue
            if tick:
                a, b = e["reads"]
                counts["slots"] += 1
                counts["cross"] += tile(a["site"]) != tile(b["site"])
                if a["atoms"] and b["atoms"]:
                    counts["occupied"] += 1
                if len(a["atoms"]) > 1 and not b["atoms"]:
                    counts["hot" if a["heat"] else "cold"] += 1
                counts[op] += 1
                if a["atoms"] or b["atoms"]:
                    left = (a["site"], previous[a["entity"]]["type"] if a["entity"] else None)
                    right = (b["site"], previous[b["entity"]]["type"] if b["entity"] else None)
                    selected.append((left, right, e["births"][0] if op == "bond" else None))
            for w in e["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                parents = e["deaths"] if entity in e["births"] else [entity]
                links = [previous[k]["id"] for k in parents]
                site = cell["site"]
                node = {
                    "id": f"{tick}/{site}",
                    "entity": entity,
                    "type": "".join(x[0] for x in cell["atoms"]),
                    "site": site,
                    "links": links,
                    "parts": links if op == "bond" else [],
                }
                nodes.append(node)
                current[entity] = node
        previous = current
        frames.append((tick, nodes))
        ledger.append(layer["ledger"])
        pairs.append(selected)
    require(len(frames) == STEPS + 1 and ledger[0]["atoms"] == STOCK, "incomplete census")
    result = measure(frames, 2)
    check_detector(frames, ledger, result, 2)
    confirmed = {k: v["confirmation"] for k, v in result["types"].items() if v["confirmation"]}
    diagnostics(frames, pairs, confirmed, counts)

    def first(rank):
        return min((v["tick"] for v in confirmed.values() if v["level"] >= rank), default=None)

    counts["success"] = int(first(3) is not None)
    counts["fourth"] = int(first(4) is not None)
    row = dict(
        key=list(key),
        initial=initial,
        head=head,
        first=first(3),
        first_four=first(4),
        depth=max(v["level"] for v in confirmed.values()),
        final_bonds=ledger[-1]["bonds"],
        open_ticks=flux["open_ticks"] if arm in GATES else STEPS,
        **{k: counts[k] for k in METRICS},
    )
    check(row)
    return row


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
