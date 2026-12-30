"""MET11. Paired Life interventions, native dependencies and held-out prediction."""

import math
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from .attribution import replay
from .plan import digest, encode, require
from .provenance import Graph

SIDE = 7
TARGET = 24
SITES = {"proxy": 0, "gate": 23, "support": 17}
DESIGN = {
    "version": "biosphere.causal-evidence.v1",
    "rule": "B3/S23",
    "boundary": "periodic",
    "side": SIDE,
    "endpoint": [1, "life", TARGET],
    "sites": SITES,
    "training": 16,
    "parents": 32,
    "seed": 711,
    "predictor": "empirical conditional majority, ties alive",
    "intervention": "flip one initial bit",
    "sham": "write its initial value",
    "primary": "support",
    "predictors": ["proxy", "gate"],
    "sampling_unit": "one generated initial grid",
    "mismatch": "withhold entire site estimate on any sham divergence",
    "interval": "pointwise two-sided Hoeffding 95% for independent parents, range [-1,1]",
    "fixed": ["other initial cells", "rule", "boundary", "update schedule", "endpoint"],
}


def neighbors(site):
    y, x = divmod(site, SIDE)
    return [
        ((y + dy) % SIDE) * SIDE + (x + dx) % SIDE
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if dx or dy
    ]


def parent(split, index):
    # Mirror a common draw at two sites. Background is independent of this draw.
    key = [DESIGN["version"], DESIGN["seed"], split, index]
    gate = int(digest([key, "gate"])[0], 16) % 2
    cells = [int(digest([key, j])[0], 16) % 2 for j in range(SIDE**2)]
    for j in neighbors(TARGET) + [TARGET]:
        cells[j] = int(j in (SITES["support"], 25))
    cells[SITES["gate"]] = cells[SITES["proxy"]] = gate
    return cells


def oracle(cells):
    result = []
    for j, v in enumerate(cells):
        count = sum(cells[k] for k in neighbors(j))
        result.append(int(count == 3 or (v and count == 2)))
    return result


def observation(cells, run_id, binary, folder):
    model = {
        "engine": "biosphere.lattice.life",
        "version": "0.1.0",
        "parameters": {"width": SIDE, "height": SIDE, "boundary": "periodic"},
        "initial": {
            "kind": "live_cells_xy",
            "cells": [[i % SIDE, i // SIDE] for i, v in enumerate(cells) if v],
        },
    }
    job = {
        "model": model,
        "stop": 1,
        "sample_protocol": 1,
        "run_id": run_id,
        "attempt_id": digest([run_id, 1]),
        "record": {
            "initial": True,
            "checkpoint_every": 1,
            "keep": ["initial", "latest"],
            "observations": [
                {"reducer": "sum_u32", "every": 1},
                {"reducer": "snapshot", "every": 1},
            ],
        },
    }
    after = oracle(cells)
    if binary:
        request = folder / "job.json"
        request.write_text(encode(job))
        out = folder / run_id
        out.mkdir()
        result = subprocess.run(
            [binary / "biosphere-trace", "life", request, out],
            capture_output=True,
            check=False,
            timeout=15,
        )
        require(
            result.returncode == 0, "native dependency trace failed " + result.stderr.decode()[:300]
        )
        lines = result.stdout.decode().splitlines()
    else:
        lines = [f"init {v}" for v in cells] + [
            " ".join(map(str, [*neighbors(j), "life", j, v])) for j, v in enumerate(after)
        ]
    graph = Graph("life", {"model": model, "seed": DESIGN["seed"]})
    graph.grid(job, None, lines, 1)
    require(
        [e["writes"][0]["value"] for e in graph.events] == cells + after, "native grid mismatch"
    )
    event = graph.events[SIDE**2 + TARGET]
    reads = [dict(graph.output(ref), producer=graph.events[ref[0]]["id"]) for ref in event["reads"]]
    require(
        [r["site"] for r in reads] == neighbors(TARGET) + [TARGET], "native dependency mismatch"
    )
    return (
        model,
        after,
        {
            "event": event["id"],
            "key": event["key"],
            "reads": reads,
            "write": event["writes"][0],
            "live_neighbors": sum(r["value"] for r in reads[:-1]),
            "direct": {k: site in {r["site"] for r in reads} for k, site in SITES.items()},
        },
    )


def branch(cells, edits, model, binary, folder):
    if binary:
        return replay(binary / "biosphere-life", folder / "arm.json", model, [cells, None], edits)
    changed = cells.copy()
    for e in edits:
        require(changed[e["site"]] == e["old"], "invalid edit precondition")
        changed[e["site"]] = e["new"]
    return bytes(changed + oracle(changed))


def paired(cells, after, model, binary, folder):
    expected = bytes(cells + after)
    control = branch(cells, [], model, binary, folder)
    require(control == expected, "control mismatch")
    tests = {}
    for key, site in SITES.items():
        sham = {"site": site, "old": cells[site], "new": cells[site]}
        flip = dict(sham, new=1 - cells[site])
        record = {}
        for label, edit in (("sham", sham), ("treatment", flip)):
            raw = branch(cells, [edit], model, binary, folder)
            record[label] = {
                "edit": edit,
                "endpoint": raw[SIDE**2 + TARGET],
                "trajectory": digest(list(raw)),
            }
            if label == "sham":
                record["matched"] = raw == control
                different = next(
                    (j for j, (u, v) in enumerate(zip(raw, control, strict=True)) if u != v), None
                )
                if different is not None:
                    tick, offset = divmod(different, SIDE**2)
                    record["first_mismatch"] = {
                        "tick": tick,
                        "site": offset,
                        "sham": raw[different],
                        "control": control[different],
                    }
            else:
                require(
                    raw == branch(cells, [edit], model, None, folder), "treatment replay mismatch"
                )
        record["delta"] = (
            record["treatment"]["endpoint"] - record["sham"]["endpoint"]
            if record["matched"]
            else None
        )
        tests[key] = record
    return {
        "control": {"endpoint": after[TARGET], "trajectory": digest(list(control))},
        "tests": tests,
    }


def predict(training, parents, site):
    def table(rows):
        counts = [[0, 0], [0, 0]]
        for r in rows:
            counts[r["cells"][site]][r["outcome"]] += 1
        return counts

    fit = table(training)
    require(all(map(sum, fit)), "missing predictor stratum")
    predictions = [int(alive >= dead) for dead, alive in fit]
    observed = table(parents)
    require(all(map(sum, observed)), "missing held-out stratum")
    rates = [Fraction(alive, dead + alive) for dead, alive in observed]
    (a, b), (c, d) = observed
    denominator = (a + b) * (c + d) * (a + c) * (b + d)
    return {
        "training_counts": fit,
        "predictions": predictions,
        "held_out_counts": observed,
        "phi": (a * d - b * c) / math.sqrt(denominator) if denominator else None,
        "risk_difference": str(rates[1] - rates[0]),
        "correct": sum(row[p] for row, p in zip(observed, predictions, strict=True)),
        "total": len(parents),
    }


def infer(parents, key):
    require(
        len(parents) == DESIGN["parents"] == len({r["parent"] for r in parents}),
        "parent roster mismatch",
    )
    tests = [r["intervention"]["tests"][key] for r in parents]
    failed = [r["parent"] for r, t in zip(parents, tests, strict=True) if not t["matched"]]
    if failed:
        return {"failed": failed, "estimate": None}
    differences = [t["delta"] for t in tests]
    n = len(differences)
    mean = Fraction(sum(differences), n)
    radius = math.sqrt(2 * math.log(40) / n)
    return {
        "failed": [],
        "estimate": {
            "parents": n,
            "mean": str(mean),
            "positive": differences.count(1),
            "negative": differences.count(-1),
            "unchanged": differences.count(0),
            "interval": [max(-1, float(mean) - radius), min(1, float(mean) + radius)],
        },
    }


def evaluate(binary=None):
    training = []
    parents = []
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for split, collection in (("training", training), ("parents", parents)):
            for i in range(DESIGN[split]):
                cells = parent(split, i)
                rid = digest(cells)
                model, after, dependency = observation(cells, rid, binary, folder)
                row = {"parent": rid, "index": i, "cells": cells, "outcome": after[TARGET]}
                if split == "parents":
                    row.update(
                        dependency=dependency,
                        intervention=paired(cells, after, model, binary, folder),
                    )
                collection.append(row)
    require(
        len({r["parent"] for r in training + parents}) == len(training + parents),
        "duplicate source grid",
    )
    return {
        "design": DESIGN,
        "design_sha256": digest(DESIGN),
        "training": training,
        "parents": parents,
        "prediction": {k: predict(training, parents, SITES[k]) for k in DESIGN["predictors"]},
        "contrasts": {k: infer(parents, k) for k in SITES},
    }


def verify(report):
    require(encode(report) == encode(evaluate()), "causal evidence replay mismatch")
