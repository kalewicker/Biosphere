"""Portable committed boundaries and deterministic E08 reports."""

import json
from dataclasses import asdict
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .ledger import require
from .world import ARMS, DESIGN, SHOCK, STOP, Agent, World, initial, step


def encode(value):
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def record(world, exchange):
    return {"state": asdict(world), **exchange}


def trajectory(world, pool=None, reverse=False):
    while world.tick < STOP:
        world, exchange = step(world, pool, reverse)
        yield record(world, exchange)


def checkpoint(records):
    return {
        "design": DESIGN,
        "phase": "committed",
        "state": records[SHOCK]["state"],
        "prefix_sha256": digest(records[: SHOCK + 1]),
        "suffix_sha256": digest(records[SHOCK + 1 :]),
    }


def restore(payload, arm):
    # Derive the legal boundary before decoding untrusted numbers or allocating a world.
    start = initial(arm)
    prefix = [record(start, {"transfers": []})]
    for row in trajectory(start):
        prefix.append(row)
        if len(prefix) == SHOCK + 1:
            break
    require(
        isinstance(payload, dict)
        and set(payload) == {"state", "design", "phase", "prefix_sha256", "suffix_sha256"}
        and encode(payload["design"]) == encode(DESIGN)
        and payload["phase"] == "committed"
        and payload["prefix_sha256"] == digest(prefix)
        and encode(payload["state"]) == encode(prefix[-1]["state"]),
        "invalid checkpoint",
    )
    state = payload["state"]
    agents = tuple(
        Agent(Q(a["store"]), a["tokens"], a["radius"], Q(a["command"])) for a in state["agents"]
    )
    return World(arm, state["tick"], tuple(map(Q, state["field"])), agents)


def replay(bundle, pool=None):
    require(isinstance(bundle, dict) and set(bundle) == set(ARMS), "incomplete checkpoint set")
    hashes = {}
    for arm in ARMS:
        payload = bundle[arm]
        world = restore(payload, arm)
        hashes[arm] = digest(list(trajectory(world, pool, reverse=True)))
        require(hashes[arm] == payload["suffix_sha256"], "suffix replay mismatch")
    return hashes


def summarize(records, reference):
    states = [r["state"] for r in records]
    ledger = [r["ledger"] for r in records[1:]]
    rows = [row for r in records for row in r["transfers"]]
    require(len({row["id"] for row in rows}) == len(rows), "reused transfer ID")
    stocks = [sum(s["field"]) for s in states]
    recovery = next(
        (i - SHOCK for i in range(SHOCK + 1, STOP + 1) if stocks[i] >= stocks[SHOCK - 1]), None
    )
    deficit = stocks[SHOCK - 1] - stocks[SHOCK]
    fraction = (stocks[-1] - stocks[SHOCK]) / deficit if deficit > 0 else None
    distance = [
        sum(abs(x - y) for x, y in zip(s["field"], ref["state"]["field"]))
        for s, ref in zip(states, reference)
    ]
    return {
        "requests": len(rows),
        "accepted": sum(r["accepted"] > 0 for r in rows),
        "rationed": sum(r["accepted"] < r["requested"] for r in rows),
        "transferred": sum(r["transferred"] for r in ledger),
        "source": sum(r["source"] for r in ledger),
        "loss": sum(r["shock"] for r in ledger),
        "processed": sum(r["processed"] for r in ledger),
        "initial": ledger[0]["before"],
        "final": ledger[-1]["after"],
        "max_abs_residual": max(abs(r["residual"]) for r in ledger),
        "recovery_ticks": recovery,
        "deficit_closed": fraction,
        "final_field": stocks[-1],
        "first_field_difference": next((i for i, d in enumerate(distance) if d), None),
        "peak_field_l1": max(distance),
        "trajectory_sha256": digest(records),
    }


def build(pool=None):
    runs = {}
    for arm in ARMS:
        start = initial(arm)
        runs[arm] = [record(start, {"transfers": []}), *trajectory(start, pool)]
    report = {arm: summarize(records, runs["reference"]) for arm, records in runs.items()}
    bundle = {arm: checkpoint(records) for arm, records in runs.items()}
    return {"report": report, "checkpoints": bundle, **runs}


def publish(root, pool=None):
    require(not root.exists(), "destination exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    data = build(pool)
    with TemporaryDirectory(dir=root.parent) as tmp:
        staging = Path(tmp) / "study"
        staging.mkdir()
        for name, value in data.items():
            (staging / f"{name}.json").write_text(
                json.dumps(value, default=str, sort_keys=True, indent=2) + "\n"
            )
        staging.rename(root)
    return data["report"]


def load(path):
    require(path.stat().st_size <= 4_000_000, "oversized artifact")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate JSON key")
        return dict(pairs)

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def verify(root, pool=None):
    data = build(pool)
    for name, expected in data.items():
        actual = load(root / f"{name}.json")
        require(encode(actual) == encode(expected), f"invalid {name} evidence")
        if name == "checkpoints":
            replay(actual, pool)
    return data["report"]
