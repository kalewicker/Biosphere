"""S04-001 runner. Keep the complete design and all attempts in an append-only journal."""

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
from benchmarks.exchange_analysis import KEYS, METRICS, check, summarize, tally
from benchmarks.scaling import schedule
from engines.chemistry.exchange import STEPS, STOCK, layers, tile
from runtime.chemistry import check_detector
from runtime.plan import digest, encode, file_id, require
from science.measurements.construction import measure


def identity():
    files = (
        "protocols/exchange-s04.md",
        "benchmarks/exchange.py",
        "benchmarks/compartment_analysis.py",
        "benchmarks/exchange_analysis.py",
        "engines/chemistry/exchange.py",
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
        "protocol": "40a194ed7424c42bd42d469511957c7c30f59a60",
        "inputs": {name: file_id(ROOT / name) for name in files},
    }


def diagnostics(frames, pairs, confirmed, counts):
    positions = [{n["entity"]: tile(n["site"]) for n in nodes} for _, nodes in frames]
    births = {}
    enrolled = set()
    encounters = []
    credited = set()
    for tick, nodes in frames:
        for n in nodes:
            entity = n["entity"]
            births.setdefault(entity, (n["type"], tile(n["site"])))
            info = confirmed.get(n["type"])
            if not info or info["level"] != 2 or info["tick"] > tick or entity in enrolled:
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
        seen = {2: set(), 3: set()}
        local = {2: {}, 3: {}}
        for a, b, child in pairs[tick]:
            parents = []
            for site, entity in (a, b):
                if not entity:
                    continue
                kind, origin = births[entity]
                info = confirmed.get(kind)
                if not info or info["level"] not in seen or info["tick"] >= tick:
                    continue
                rank = info["level"]
                seen[rank].add(kind)
                local[rank].setdefault(tile(site), set()).add(kind)
                parents.append(
                    {
                        "id": entity,
                        "type": kind,
                        "birth": origin,
                        "tile": tile(site),
                        "confirmed": info["tick"],
                        "level": rank,
                    }
                )
            if (
                len(parents) != 2
                or parents[0]["level"] != parents[1]["level"]
                or parents[0]["type"] == parents[1]["type"]
            ):
                continue
            rank = parents[0]["level"]
            fate = "blocked"
            new = False
            if child:
                fate = "lost"
                if tick + 2 <= STEPS and child in positions[tick + 2]:
                    fate = "survived"
                    product = births[child][0]
                    info = confirmed[product]
                    if (
                        info["tick"] == tick + 2
                        and info["level"] == rank + 1
                        and product not in credited
                    ):
                        credited.add(product)
                        new = True
                elif tick + 2 > STEPS and child in positions[-1]:
                    fate = "censored"
            event = {
                "level": rank,
                "tick": tick,
                "parents": parents,
                "child": child,
                "fate": fate,
                "new_type": new,
            }
            encounters.append(event)
            tally(event, counts)
        for rank, prefix in ((2, ""), (3, "higher_")):
            counts[prefix + "present"] += bool(seen[rank])
            counts[prefix + "distinct"] += len(seen[rank]) > 1
            counts[prefix + "together"] += any(len(s) > 1 for s in local[rank].values())
    return encounters


def trajectory(key):
    seed, arm = key
    frames = []
    ledger = []
    pairs = []
    previous = {}
    head = None
    counts = Counter()
    for tick, layer in layers(seed, arm):
        head = digest([head, tick, layer])
        if tick == 0:
            initial = head
        nodes = []
        current = {}
        selected = []
        for e in layer["events"]:
            op = e["key"][1]
            if op == "exchange":
                counts["exchanges"] += 1
                counts["small"] += sum(len(c["atoms"]) for c in e["reads"]) < 4
                continue
            if op == "shuffle":
                continue
            if tick:
                a, b = e["reads"]
                counts["slots"] += 1
                if tile(a["site"]) != tile(b["site"]):
                    counts["cross"] += 1
                    counts["cross_" + op] += 1
                if a["atoms"] and b["atoms"]:
                    counts["occupied"] += 1
                if len(a["atoms"]) > 1 and not b["atoms"]:
                    counts["hot" if a["heat"] else "cold"] += 1
                counts[op] += 1
                if a["atoms"] or b["atoms"]:
                    left = (a["site"], a["entity"])
                    right = (b["site"], b["entity"])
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
    encounters = diagnostics(frames, pairs, confirmed, counts)
    counts["level_three_types"] = sum(v["level"] == 3 for v in confirmed.values())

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
        encounters=encounters,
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
