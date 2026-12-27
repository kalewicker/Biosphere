"""Calibration against a separate simulator ledger, with fixed engineering gates."""

import itertools
from collections import Counter

from engines.assembler.world import TICKS, WORLDS, simulate
from science.measurements.construction import measure

from .complexity import Depth
from .plan import digest, encode, require

SEEDS = tuple(range(41, 47))
PROBABILITIES = (0, 0.05, 0.25, 1)
SURVIVAL = 2
ACTIVATION = {
    "population": "feed_refused",
    "decay": "extra_decay",
    "types": "type_refused",
    "scheduler": "starved",
    "timer": "disabled",
}


def detect(history, survival, *, horizon=TICKS):
    """Reconstruct censuses and observations without world, seed or truth."""
    depth = Depth()
    live = {}
    previous = {}
    identities = {}
    frames = []
    require(
        type(horizon) is int and 1 <= horizon <= TICKS and len(history) == horizon + 1,
        "incomplete assembler history",
    )
    for tick, events in enumerate(history):
        depth.add(tick, events, [])
        born = {}
        for event in events:
            clock, op = event["key"]
            key = event["id"]
            parents = [p["producer"] for p in event["reads"]]
            require(
                clock == tick
                and (op == "init") == (tick == 0)
                and len(parents) == {"init": 0, "feed": 0, "join": 2, "decay": 1}[op]
                and len(set(parents)) == len(parents)
                and all(p in previous and p in live for p in parents)
                and (op != "join" or live[parents[0]] != live[parents[1]])
                and (event["output"] is None) == (op == "decay")
                and not event["rivals"],
                "invalid assembler transition",
            )
            for p in parents:
                del live[p]
            if op != "decay":
                live[key] = event["output"]
                born[key] = [previous[p] for p in parents]
        nodes = []
        current = {}
        for i, key in enumerate(sorted(live)):
            observation = f"{tick}:{i}"
            current[key] = observation
            if key in born:
                links = born[key]
                identities[observation] = key
            else:
                links = [previous[key]]
            nodes.append(
                {"id": observation, "type": live[key], "links": links, "parts": born.get(key, [])}
            )
        frames.append((tick, nodes))
        previous = current
    result = measure(frames, survival)
    result["parents"] = {
        identities[t["id"]]: sorted(identities[p] for p in t["parents"]) for t in result["tracks"]
    }
    result["depths"] = depth.depth
    result["causal_depth"] = depth.result()
    return result


def differences(expected, found):
    keys = expected.keys() | found.keys()
    wrong = sorted(
        k for k in keys if k not in expected or k not in found or expected[k] != found[k]
    )
    return {
        "expected": len(expected),
        "measured": len(found),
        "errors": len(wrong),
        "examples": wrong[:3],
    }


def score(truth, result, survival):
    """Read lifespans directly. No reconstruction from the observed tracks."""
    items = truth["items"]
    baseline = {v["kind"] for v in items.values() if v["born"] == 0}
    expected = {}
    for item in items.values():
        tick = item["born"] + survival
        kind = item["kind"]
        if tick < item["end"] and (kind not in expected or tick < expected[kind][1]):
            expected[kind] = (item["level"], tick, kind not in baseline)
    found = {}
    for kind, record in result["types"].items():
        c = record["confirmation"]
        if c:
            found[kind] = (c["level"], c["tick"], c["novel"])
    counts = Counter(str(level) for level, _, _ in expected.values())
    checks = {
        "confirmations": differences(expected, found),
        "parents": differences(
            {k: sorted(v["parents"]) for k, v in items.items()}, result["parents"]
        ),
        "depths": differences(truth["depths"], result["depths"]),
    }
    reuse = result["reuse_depth"]
    maximum = max(map(int, counts), default=None)
    novelty = sum(v[2] for v in expected.values())
    passed = (
        all(c["errors"] == 0 for c in checks.values())
        and reuse["types_per_level"] == counts
        and maximum == reuse["maximum"]
        and novelty == result["persistent_novelty"]
        and result["causal_depth"]["maximum"] == max(truth["depths"].values(), default=None)
    )
    return {
        "passed": passed,
        "comparisons": checks,
        "true_maximum": maximum,
        "measured_maximum": reuse["maximum"],
        "types_per_level": reuse["types_per_level"],
        "true_novelty": novelty,
        "measured_novelty": result["persistent_novelty"],
        "computational_depth": result["causal_depth"]["maximum"],
    }


def trial(world, seed, probability, survival=SURVIVAL, evidence=False):
    history, truth = simulate(world, seed, probability)
    observed = detect(history, survival)
    report = score(truth, observed, survival)
    report.update(
        world=world,
        seed=seed,
        probability=probability,
        survival=survival,
        counters=truth["counters"],
        history_digest=digest(history),
        ledger_digest=digest(truth),
        measurement_digest=digest(observed),
    )
    if evidence:
        report.update(events=history, truth=truth, measurement=observed)
    return report


def panel():
    rows = []
    means = []
    for p in PROBABILITIES:
        group = [trial("intact", seed, p) for seed in SEEDS]
        rows.extend(group)
        levels = [r["measured_maximum"] for r in group]
        means.append(None if None in levels else sum(levels) / len(levels))
    references = {r["seed"]: r["history_digest"] for r in group}
    for world in WORLDS[1:]:
        rows.extend(trial(world, seed, 1) for seed in SEEDS)
    checks = {
        "exact": all(r["passed"] for r in rows),
        "zero": all(r["measured_maximum"] == 0 for r in rows if r["probability"] == 0),
        "increasing": None not in means and all(a < b for a, b in itertools.pairwise(means)),
        "faults": all(
            r["counters"].get(ACTIVATION[r["world"]], 0) > 0
            for r in rows
            if r["world"] in ACTIVATION
        ),
        "isolated": all(
            not r["counters"].get("join") for r in rows if r["world"] in ("maker", "joiner")
        ),
        "paired": all(
            r["history_digest"] == references[r["seed"]] for r in rows if r["world"] == "connected"
        ),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "probabilities": PROBABILITIES,
        "mean_maximum": means,
        "seeds": SEEDS,
        "trials": rows,
    }


def execute(args):
    if args.world:
        result = trial(args.world, args.seed, args.probability, args.survival, evidence=True)
    else:
        require(
            (args.seed, args.probability, args.survival) == (41, 1, SURVIVAL),
            "custom parameters require --world",
        )
        result = panel()
    result.update(format="biosphere.assembler.v1", ticks=TICKS)
    result["digest"] = digest(result)
    if args.export:
        with args.export.open("x") as f:
            f.write(encode(result) + "\n")
        return {
            k: v for k, v in result.items() if k not in ("events", "truth", "measurement", "trials")
        }
    return result
