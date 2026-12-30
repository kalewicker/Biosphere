"""Exact Life neighborhoods and frozen, matched Museum campaigns."""

import json
import math
import random
import statistics
import tempfile
from itertools import pairwise
from pathlib import Path

from . import museum
from .plan import digest, encode, integer, require
from .project import Project
from .timeline import step
from .visual import World, fingerprint

FEATURES = {
    "Initial": "cells",
    "Mean": "cells",
    "Range": "cells",
    "Activity": "changes/tick",
    "Final": "cells",
}
MAPS = {"Size and activity": [0, 3], "Range and mean": [2, 1], "Initial and final": [0, 4]}
METRICS = ("Euclidean", "Manhattan")


def examples(store):
    for name, shape in [
        ("Block", ["11", "11"]),
        ("Blinker", ["111"]),
        ("Glider", ["010", "001", "111"]),
        ("Toad", ["0111", "1110"]),
        ("Beacon", ["1100", "1100", "0011", "0011"]),
        ("R pentomino", ["011", "110", "010"]),
        ("Pair", ["11"]),
        ("Line", ["11111"]),
    ]:
        cells = bytearray(32 * 24)
        for y, row in enumerate(shape):
            for x, c in enumerate(row):
                cells[(10 + y) * 32 + 14 + x] = int(c)
        frame = museum.life_frame(32, 24, True, 0, bytes(cells))
        store.add(name, museum.capture(World(frame, {"atlas": name})))


def clip(data):
    target = museum.blank(data)
    sites = museum.mapping(data, target, 0, 0)
    require(
        len(sites) <= 10000 and min(target.width, target.height) >= 3, "Outside Life recipe limits"
    )
    cells = bytearray(target.width * target.height)
    for _, i in sites:
        cells[i] = 1
    frames = [museum.life_frame(target.width, target.height, target.periodic, 0, bytes(cells))]
    for _ in range(12):
        frames.append(step(frames[-1]))
    return frames


def describe(data):
    frames = clip(data)
    f = frames[0]
    counts = [sum(a.raw[28:]) for a in frames]
    changes = sum(
        sum(x != y for x, y in zip(a.raw[28:], b.raw[28:], strict=True))
        for a, b in pairwise(frames)
    )
    return {
        "state": fingerprint(f),
        "source": digest(data),
        "grid": [f.width, f.height, f.periodic],
        "raw": [
            counts[0],
            statistics.mean(counts),
            max(counts) - min(counts),
            changes / 12,
            counts[-1],
        ],
        "missing": [False] * len(FEATURES),
    }


def fit(store):
    rows = {}
    excluded = {}
    for uid, meta in store.entries():
        if meta["kind"] != "life":
            excluded[uid] = meta["kind"]
            continue
        try:
            rows[uid] = describe(store.get(uid))
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            excluded[uid] = str(exc)
    norms = []
    for values in zip(*(rows[k]["raw"] for k in sorted(rows)), strict=True):
        norms.append([statistics.mean(values), statistics.pstdev(values) or 1])
    return {
        "schema": "life-atlas-v1",
        "features": list(FEATURES),
        "units": list(FEATURES.values()),
        "rows": rows,
        "excluded": excluded,
        "normalizer": norms,
    }


def scores(fit, uid):
    return [
        (v - m) / s for v, (m, s) in zip(fit["rows"][uid]["raw"], fit["normalizer"], strict=True)
    ]


def project(fit, axes):
    return {k: [scores(fit, k)[j] for j in MAPS[axes]] for k in fit["rows"]}


def neighbors(fit, uid, metric):
    require(metric in METRICS, "Unknown distance")

    def distance(other):
        a, b = scores(fit, uid), scores(fit, other)
        return (
            math.dist(a, b)
            if metric == "Euclidean"
            else sum(abs(x - y) for x, y in zip(a, b, strict=True))
        )

    return sorted((distance(k), k) for k in fit["rows"] if k != uid)


def freeze(fit, selected, axes, metric, seed):
    rows = fit["rows"]
    ids = sorted(set(selected))
    require(axes in MAPS and metric in METRICS, "Unknown map or distance")
    require(1 <= len(ids) <= 32 and set(ids) <= rows.keys(), "Select 1–32 Life cards")
    used = {rows[k]["state"] for k in ids}
    require(len(used) == len(ids), "Selection includes duplicate initial worlds")
    rng = random.Random(integer(seed, 0))
    pairs = []
    for uid in ids:
        pool = {}
        for k in sorted(rows):
            r = rows[k]
            if r["grid"] == rows[uid]["grid"] and r["state"] not in used:
                pool.setdefault(r["state"], k)
        require(
            pool,
            "Need another distinct unselected world of the same size and boundary for each control",
        )
        state = rng.choice(sorted(pool))
        pairs.append({"selected": uid, "random": pool[state]})
        used.add(state)
    return {
        "fit": fit,
        "projection": {"version": "axes-v1", "name": axes, "axes": MAPS[axes], "seed": None},
        "metric": metric,
        "sampling": "uniform-distinct-grid-v1",
        "seed": seed,
        "pairs": pairs,
    }


def pins(store, study=None):
    with store.library.db() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS atlas_pins(id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
        )
        if study:
            db.execute(
                "INSERT OR IGNORE INTO atlas_pins VALUES(?,?)", (digest(study), encode(study))
            )
        results = {}
        for key, payload in db.execute("SELECT id,payload FROM atlas_pins ORDER BY rowid DESC"):
            item = json.loads(payload)
            require(digest(item) == key, "Changed Atlas pin")
            results[key] = item
        return results


def question(arm, uid, lock):
    return f"Atlas {lock} {arm} {uid} final count under each boundary?"


def recipe(data, arm, uid, lock):
    c = data["context"]
    w = c["width"]
    return {
        "schema_version": 1,
        "study": {
            "id": arm + "_" + uid[:24],
            "question": question(arm, uid, lock),
            "mode": "diagnostic",
            "primary_endpoint": "final_live_count",
        },
        "model": {
            "engine": "biosphere.lattice.life",
            "version": "0.1.0",
            "parameters": {
                "width": w,
                "height": c["height"],
                "boundary": "periodic" if c["periodic"] else "fixed_zero",
            },
            "initial": {"kind": "live_cells_xy", "cells": [[i % w, i // w] for i in data["sites"]]},
        },
        "treatments": [
            {"id": name, "set": {"/model/parameters/boundary": value}}
            for name, value in (("torus", "periodic"), ("wall", "fixed_zero"))
        ],
        "replication": {"seeds": [17], "pairing": "by_seed"},
        "execution": {
            "backend": "cpu",
            "placement": "require",
            "numeric_mode": "reference",
            "stop": {"clock": "tick", "at": 48},
            "max_workers": 1,
            "budget_per_run": {"wall_seconds": 120, "host_mib": 512, "device_mib": 128},
        },
        "record": {
            "initial": True,
            "checkpoint_every": 12,
            "keep": ["initial", "latest", "pinned"],
            "observations": [
                {"id": "live_count", "source": "observe.grid_u8", "every": 1, "reducer": "sum_u32"},
                {"id": "state", "source": "observe.grid_u8", "every": 4, "reducer": "snapshot"},
            ],
        },
        "analysis": {
            "endpoints": [{"id": "final_live_count", "series": "live_count", "at": 48}],
            "compare": ["torus", "wall"],
            "outputs": ["markdown", "parquet", "csv"],
        },
    }


def create(store, root, study):
    root = Path(root)
    require(not root.exists() and not root.is_symlink(), "Choose a new project folder")
    fit = study["fit"]
    expected = freeze(
        fit,
        [p["selected"] for p in study["pairs"]],
        study["projection"]["name"],
        study["metric"],
        study["seed"],
    )
    require(digest(study) == digest(expected), "Changed sampling plan")
    lock = digest(study)
    tasks = []
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp) / "project"
        project = Project(stage, store.library.binary)
        project.create("Atlas · Life boundary study")
        folder = stage / "atlas"
        folder.mkdir()
        (folder / "selection.json").write_text(encode(study))
        for i, pair in enumerate(study["pairs"]):
            for arm in ("selected", "random"):
                uid = pair[arm]
                data = store.get(uid)
                require(describe(data) == fit["rows"][uid], "Changed source specimen")
                name = f"{arm}_{i}_{uid[:16]}"
                path = folder / (name + ".yaml")
                path.write_text(encode(recipe(data, arm, uid, lock)))
                tasks.append({"kind": "study", "id": name, "recipe": path.name})
        manifest = folder / "project.json"
        manifest.write_text(
            encode(
                {
                    "name": "atlas_" + lock[:32],
                    "version": 1,
                    "tasks": tasks,
                    "limits": {"slots": 1, "host_mib": 1024, "device_mib": 0, "disk_mib": 2048},
                }
            )
        )
        project.submit(manifest)
        require(not root.exists() and not root.is_symlink(), "Destination appeared during creation")
        stage.rename(root)


def results(project):
    """Join frozen assignments to checked project reports without dropping incomplete pairs."""
    study = json.loads((project.root / "atlas/selection.json").read_bytes())
    require(
        isinstance(study, dict)
        and isinstance(study.get("pairs"), list)
        and 1 <= len(study["pairs"]) <= 32,
        "Invalid Atlas selection",
    )
    lock = digest(study)
    pairs = []
    with project.transaction() as state:
        for i, pair in enumerate(study["pairs"]):
            keys = {}
            for arm in ("selected", "random"):
                uid = pair[arm]
                key = f"atlas_{lock[:32]}/{arm}_{i}_{uid[:16]}"
                require(key in state.tasks, "Changed Atlas selection")
                doc = json.loads(state.tasks[key]["input"])
                require(
                    doc["study"]["question"] == question(arm, uid, lock), "Changed Atlas identity"
                )
                keys[arm] = key
            pairs.append(keys)
    rows = []
    for pair, keys in zip(study["pairs"], pairs, strict=True):
        row = {}
        for arm, key in keys.items():
            task = project.inspect(key)
            values = {}
            if task["state"] == "completed":
                runs = task["attempts"][-1]["report"]["runs"]
                values = {r["treatment"]: r["value"] for r in runs}
                require(set(values) == {"torus", "wall"}, "Missing boundary trial")
            row[arm] = {"id": pair[arm], "state": task["state"], "final": values}
        if all(r["final"] for r in row.values()):
            row["selected_minus_random"] = {
                k: row["selected"]["final"][k] - row["random"]["final"][k]
                for k in ("torus", "wall")
            }
        rows.append(row)
    return {"selection_sha256": lock, "seed": study["seed"], "pairs": rows}
