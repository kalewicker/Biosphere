"""LIB03. Paired resource demonstration on the E08 integer clocks."""

import json
import sys
from dataclasses import asdict, replace
from fractions import Fraction as Q
from pathlib import Path

from runtime.plan import integer, require, unique

from . import world
from .study import digest, encode

ARMS = ("reference", "constant", "shuffled", "frozen", "no_transport")


def validate(config):
    require(
        isinstance(config, dict) and config.keys() == {"offsets", "boundary", "loss"},
        "invalid resource design",
    )
    offsets = config["offsets"]
    require(
        isinstance(offsets, list)
        and len(offsets) == 6
        and all(integer(i, 0, world.N - 1) >= 0 for i in offsets)
        and len(set(offsets)) == 6,
        "expected six distinct field offsets",
    )
    integer(config["boundary"], 1, world.STOP - 1)
    loss = config["loss"]
    require(isinstance(loss, list) and len(loss) == 2, "expected loss fraction")
    integer(loss[0], 1, integer(loss[1], 1, 1024))
    fraction = Q(*loss)
    return dict(config, offsets=sorted(offsets), loss=[fraction.numerator, fraction.denominator])


def start(arm, offset):
    w = world.initial(arm)
    return replace(w, field=tuple(w.field[(i + offset) % world.N] for i in range(world.N**2)))


def stock(w):
    return sum(w.field) + sum(a.store for a in w.agents)


def damage(w, fraction):
    return replace(
        w,
        field=tuple(x * (1 - fraction) for x in w.field),
        agents=tuple(replace(a, radius=1) for a in w.agents),
    )


def check(before, after, event):
    ledger = event["ledger"]
    transfers = event["transfers"]
    require(len({r["id"] for r in transfers}) == len(transfers), "duplicate transfer")
    debited = list(before.field)
    expected = (
        {
            (i, j): cell
            for i, a in enumerate(before.agents)
            for j, cell in enumerate(world.sites(i, a.radius))
        }
        if before.arm != "no_transport"
        else {}
    )
    for r in transfers:
        i, j = r["agent"], r["port"]
        require(
            expected.pop((i, j), None) == r["cell"]
            and r["id"] == f"{before.arm}/{after.tick}/{i}/{j}"
            and 0 <= r["accepted"] <= r["requested"],
            "invalid transfer posting",
        )
        debited[r["cell"]] -= r["accepted"]
    require(
        not expected and min(debited) >= 0 and tuple(world.diffuse(debited)) == after.field,
        "field debit mismatch",
    )
    accepted = sum(r["accepted"] for r in transfers)
    processed = sum(b.tokens - a.tokens for a, b in zip(before.agents, after.agents, strict=True))
    require(
        ledger["before"] == stock(before)
        and ledger["after"] == stock(after)
        and ledger["shock"] == ledger["residual"] == 0
        and ledger["source"] == world.SOURCE * world.N**2
        and ledger["processed"] == processed
        and ledger["transferred"] == accepted
        and sum(before.field) + ledger["source"] - accepted == sum(after.field),
        "resource audit failed",
    )
    for i, (a, b) in enumerate(zip(before.agents, after.agents, strict=True)):
        credit = sum(r["accepted"] for r in transfers if r["agent"] == i)
        require(a.store + credit == b.store + b.tokens - a.tokens, "receiver audit failed")


def simulate(w, reverse):
    states = [w]
    events = []
    while w.tick < world.STOP:
        new, event = world.step(w, reverse=reverse, scheduled_shock=False)
        check(w, new, event)
        states.append(new)
        events.append(event)
        w = new
    return states, events


def shape(w):
    return {(i, site) for i, a in enumerate(w.agents) for site in world.sites(i, a.radius)}


def score(states, events, reference, loss):
    # Compare function and particle geometry at aligned ticks, including the intervention.
    function = [e["ledger"]["processed"] for e in events]
    distance = [len(shape(w) ^ shape(reference[w.tick])) for w in states]
    field = [
        sum(abs(x - y) for x, y in zip(w.field, reference[w.tick].field, strict=True))
        for w in states
    ]
    recovered = (
        next((i for i in range(len(distance)) if not any(distance[i:])), None)
        if distance[0]
        else None
    )
    source = sum(e["ledger"]["source"] for e in events)
    residual = stock(states[0]) + source - sum(function) - stock(states[-1])
    require(residual == 0, "trial inventory mismatch")
    return {
        "processed": sum(function),
        "function": function,
        "shape_difference": distance,
        "shape_displaced": bool(distance[0]),
        "shape_recovery_ticks": recovered,
        "peak_field_l1": max(field),
        "final_field_l1": field[-1],
        "opening": stock(states[0]) + loss,
        "damage_loss": loss,
        "source": source,
        "closing": stock(states[-1]),
        "residual": residual,
    }


def publish(path, data, mode):
    payload = (encode(data) + "\n").encode()
    require(not path.is_symlink(), "unexpected evidence link")
    if mode == "verify" or path.exists():
        require(path.read_bytes() == payload, "resource evidence mismatch: " + path.name)
    else:
        temp = path.with_suffix(".pending")
        require(not temp.is_symlink(), "unexpected staging link")
        temp.write_bytes(payload)
        temp.replace(path)
    return digest(data)


def panel(config, root, mode):
    require(mode in ("run", "resume", "verify"), "invalid resource mode")
    config = validate(config)
    if mode != "verify":
        root.mkdir(exist_ok=mode == "resume")
    trials = []
    boundary = config["boundary"]
    fraction = Q(*config["loss"])

    def save(offset, arm, branch, states, events, reference, loss=0, parent=None):
        key = f"{offset}-{arm}-{branch}"
        evidence = {
            "design": config,
            "id": key,
            "parent": parent,
            "states": [asdict(w) for w in states],
            "events": events,
        }
        scores = score(states, events, reference, loss)
        sha = publish(root / (key + ".json"), evidence, mode)
        row = dict(scores, id=key, offset=offset, arm=arm, branch=branch, parent=parent, sha256=sha)
        trials.append(row)
        return row

    for offset in config["offsets"]:
        for arm in (*ARMS, "empty"):
            states, events = simulate(start(arm, offset), mode == "verify")
            if arm == "reference":
                full = states
            if arm == "empty":
                save(offset, arm, "background", states, events, full)
                continue
            base = save(offset, arm, "model", states, events, full)
            w = states[boundary]
            parent = {"id": base["id"], "tick": boundary, "state_sha256": digest(asdict(w))}
            for label in ("sham", "damaged"):
                child = w if label == "sham" else damage(w, fraction)
                suffix, rows = simulate(child, mode == "verify")
                if label == "sham":
                    require(
                        suffix == states[boundary:] and rows == events[boundary:], "sham divergence"
                    )
                loss = stock(w) - stock(child)
                require(
                    loss == (0 if label == "sham" else fraction * sum(w.field)),
                    "unposted intervention",
                )
                result = save(offset, arm, label, suffix, rows, states, loss, parent)
                result["processed_difference"] = result["processed"] - sum(
                    base["function"][boundary:]
                )
    report = {
        "schema": "biosphere.resource-panel.v1",
        "design": config,
        "models": 30,
        "children": 60,
        "backgrounds": 6,
        "accounting": "passed",
        "trials": trials,
    }
    publish(root / "report.json", report, mode)
    return report


if __name__ == "__main__":
    command, folder, source = sys.argv[1:]
    panel(json.loads(Path(source).read_text(), object_pairs_hook=unique), Path(folder), command)
