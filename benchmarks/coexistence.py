"""S05-001 parallel production, material capacity and scheduled exchange."""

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
from benchmarks.coexistence_analysis import KEYS, availability, check, summarize
from benchmarks.scaling import schedule
from engines.chemistry.compartments import tile
from engines.chemistry.parallel import END, RELEASE, layers
from runtime.chemistry import check_detector
from runtime.plan import digest, encode, file_id, require
from science.measurements.construction import measure


def identity():
    files = (
        "protocols/coexistence-s05.md",
        "benchmarks/coexistence.py",
        "benchmarks/coexistence_analysis.py",
        "benchmarks/scaling.py",
        "benchmarks/scaling_analysis.py",
        "engines/chemistry/parallel.py",
        "engines/chemistry/exchange.py",
        "engines/chemistry/compartments.py",
        "engines/chemistry/transport.py",
        "engines/chemistry/world.py",
        "runtime/plan.py",
        "runtime/chemistry.py",
        "science/measurements/construction.py",
    )
    return {
        "protocol": "45ca10ca6dbb69c8ced632d9d27119b6ef5865ec",
        "inputs": {k: file_id(ROOT / k) for k in files},
    }


def detector(frames, ledger):
    result = measure(frames, 2)
    check_detector(frames, ledger, result, 2)
    return {k: v["confirmation"] for k, v in result["types"].items() if v["confirmation"]}


def isolation(frames):
    levels = []
    for chamber in range(2):
        subset = [(t, [n.copy() for n in nodes if n["chamber"] == chamber]) for t, nodes in frames]
        ledger = [
            {"chains": len(nodes), "atoms": sum(len(n["type"]) for n in nodes)}
            for _, nodes in subset
        ]
        levels.append(detector(subset, ledger))
    return {
        **availability(frames, levels),
        "first": [
            min((v["tick"] for v in table.values() if v["level"] == 3), default=None)
            for table in levels
        ],
    }


def encounters(pairs, confirmed, frames):
    last = {n["entity"]: t for t, nodes in frames for n in nodes}
    found = []
    for tick, a, b, child in pairs:
        if a == b or not all(
            k in confirmed and confirmed[k]["level"] == 3 and confirmed[k]["tick"] < tick
            for k in (a, b)
        ):
            continue
        require(bool(child) == (a[-1] != b[0]), "inconsistent bond")
        fate = "blocked"
        if child:
            fate = (
                "survived"
                if last[child] >= tick + 2
                else "censored"
                if last[child] == END
                else "lost"
            )
        found.append({"tick": tick, "parents": [a, b], "child": child, "fate": fate})
    return found


def trajectory(key):
    seed, arm = key
    head = None
    previous = {}
    frames = []
    ledger = []
    pairs = []
    counts = Counter()
    for tick, layer in layers(seed, arm):
        head = digest([head, tick, layer])
        if tick == 0:
            initial = head
            nested = layer["nested"]
        if tick == RELEASE:
            prefix = head
        ledger.append(layer["ledger"])
        counts["transfers"] += len(layer["bridge"])
        counts["moved"] += sum(len(c["atoms"]) for e in layer["bridge"] for c in e["reads"])
        nodes = []
        current = {}
        for chamber, events in enumerate(layer["chambers"]):
            for event in events:
                op = event["key"][1]
                if op in ("shuffle", "exchange"):
                    continue
                if tick:
                    counts["slots"] += 1
                    counts[op] += 1
                    a, b = event["reads"]
                    if a["entity"] and b["entity"]:
                        pairs.append(
                            (
                                tick,
                                previous[a["entity"]]["type"],
                                previous[b["entity"]]["type"],
                                event["births"][0] if op == "bond" else None,
                            )
                        )
                for w in event["writes"]:
                    cell = w["after"]
                    entity = cell["entity"]
                    if not entity:
                        continue
                    parents = event["deaths"] if entity in event["births"] else [entity]
                    links = [previous[p]["id"] for p in parents]
                    site = cell["site"]
                    node = {
                        "entity": entity,
                        "type": "".join(atom[0] for atom in cell["atoms"]),
                        "chamber": chamber,
                        "tile": tile(site),
                        "id": f"{tick}/{chamber}/{site}",
                        "links": links,
                        "parts": links if op == "bond" else [],
                    }
                    current[entity] = node
                    nodes.append(node)
        previous = current
        frames.append((tick, nodes))
    require(len(frames) == END + 1, "missing census")
    confirmed = detector(frames, ledger)

    def first(rank):
        return min((v["tick"] for v in confirmed.values() if v["level"] >= rank), default=None)

    found = encounters(pairs, confirmed, frames)
    row = {
        "key": list(key),
        "head": head,
        "initial": initial,
        "nested": nested,
        "prefix": prefix,
        "slots": counts["slots"],
        "bonds": counts["bond"],
        "cuts": counts["cleave"],
        "final_bonds": ledger[-1]["bonds"],
        "transfers": counts["transfers"],
        "moved": counts["moved"],
        "third": int(first(3) is not None),
        "fourth": int(first(4) is not None),
        "first": first(3),
        "first_four": first(4),
        "types": sum(v["level"] == 3 for v in confirmed.values()),
        "encounters": found,
        "matched": len(found),
        "products": sum(bool(e["child"]) for e in found),
        "survived": sum(e["fate"] == "survived" for e in found),
        "censored": sum(e["fate"] == "censored" for e in found),
        **availability(frames, [confirmed, confirmed]),
        "local": isolation(frames) if arm[1] == "I" else None,
    }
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
