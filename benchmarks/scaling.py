"""S01-001. Fixed trajectories, append-only attempts and deterministic replay."""

import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from itertools import product
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.chemistry import world
from runtime.chemistry import check_detector
from runtime.plan import digest, encode, file_id, require
from science.measurements.construction import measure

SEEDS = range(1101, 1133)
SIDES = (4, 8, 16)
CLOCKS = (24, 48, 96, 192, 384)
KEYS = list(product(SEEDS, SIDES, (False, True)))
PROTOCOL = "protocols/scaling-s01.md"


def identity():
    files = [
        PROTOCOL,
        "engines/chemistry/world.py",
        "runtime/chemistry.py",
        "science/measurements/construction.py",
        "benchmarks/scaling.py",
        "benchmarks/scaling_analysis.py",
    ]
    return {
        "protocol": "e5260090b1636c2032a8417e63173924a8adf08e",
        "inputs": {name: file_id(ROOT / name) for name in files},
    }


def trajectory(key):
    seed, side, shuffle = key
    frames = []
    ledger = []
    previous = {}
    counts = Counter()
    readings = []
    head = None
    for tick, layer in world.scaling_layers(seed, side, shuffle):
        head = digest([head, tick, layer])
        if not tick:
            initial = head
        ledger.append(layer["ledger"])
        nodes = []
        current = {}
        for e in layer["events"]:
            op = e["key"][1]
            counts[op] += 1
            if op == "shuffle":
                continue
            for w in e["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if entity is None:
                    continue
                name = f"{tick}/{cell['site']}"
                current[entity] = name
                parents = e["deaths"] if entity in e["births"] else [entity]
                links = [previous[k] for k in parents]
                nodes.append(
                    {
                        "id": name,
                        "entity": entity,
                        "type": "".join(a[0] for a in cell["atoms"]),
                        "links": links,
                        "parts": links if op == "bond" else [],
                    }
                )
        previous = current
        frames.append((tick, nodes))
        if tick in CLOCKS:
            readings.append(
                {
                    "tick": tick,
                    "bonds": ledger[-1]["bonds"],
                    "joins": counts["bond"],
                    "cuts": counts["cleave"],
                }
            )
    result = measure(frames, 2)
    census = check_detector(frames, ledger, result, 2)
    require(
        census["ticks"] == 385 and counts["shuffle"] == 384 * side**2 * int(shuffle),
        "missing clock or shuffle",
    )
    confirmations = [v["confirmation"] for v in result["types"].values() if v["confirmation"]]
    for row in readings:
        retained = [c for c in confirmations if c["tick"] <= row["tick"]]
        row.update(
            depth=max((c["level"] for c in retained), default=None),
            novelty=sum(c["novel"] for c in retained),
        )
        require(
            row["depth"] is not None and row["joins"] - row["cuts"] == row["bonds"],
            "invalid census",
        )
    return {"key": list(key), "initial": initial, "head": head, "readings": readings}


def schedule(pool, keys, record, deadline, worker=trajectory):
    pending = {}
    remaining = iter(keys)
    stopped = False
    results = {}
    while True:
        while not stopped and len(pending) < 4:
            key = next(remaining, None)
            if key is None:
                break
            if monotonic() >= deadline:
                record({"state": "deadline"})
                stopped = True
                break
            record({"key": key, "state": "started"})
            try:
                pending[pool.submit(worker, key)] = key
            except Exception as exc:  # noqa: BLE001 - record worker failures without retry
                record({"key": key, "state": "failed", "error": str(exc)})
                stopped = True
        if not pending:
            break
        for future in wait(pending, return_when=FIRST_COMPLETED).done:
            key = pending.pop(future)
            try:
                row = future.result()
                require(tuple(row["key"]) == key, "worker key mismatch")
            except Exception as exc:  # noqa: BLE001 - record worker failures without retry
                record({"key": key, "state": "failed", "error": str(exc)})
                stopped = True
            else:
                results[key] = row
                record({"state": "completed", **row})
    require(len(results) == len(keys), "incomplete cohort, see journal")
    return [results[k] for k in keys]


def run(folder):
    from benchmarks.scaling_analysis import summarize

    folder.mkdir()
    scope = identity()
    with (folder / "journal.jsonl").open("x") as log:

        def append(row):
            log.write(encode(row) + "\n")
            log.flush()
            os.fsync(log.fileno())

        append({"state": "registered", "keys": KEYS, **scope})
        with ProcessPoolExecutor(max_workers=4) as pool:
            rows = schedule(pool, KEYS, append, monotonic() + 1200)
        require(identity() == scope, "source changed during run")
        summary = summarize(rows)
        payload = {**scope, "rows": rows, "summary": summary}
        payload["digest"] = digest(payload)
        with (folder / "receipt.json").open("x") as f:
            f.write(encode(payload) + "\n")
        append({"state": "closed", "digest": payload["digest"]})
    print(json.dumps(summary["decisions"], indent=2))


def verify(path, replay):
    from benchmarks.scaling_analysis import summarize

    data = json.loads(path.read_bytes())
    require(data.pop("digest") == digest(data), "receipt mismatch")
    require(data["summary"] == summarize(data["rows"]), "summary mismatch")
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
