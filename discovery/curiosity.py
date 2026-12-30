"""DIS09. Goal-directed mutation and matched random search over binary CPU rules."""

import math
import subprocess
from collections import Counter
from hashlib import sha256

from runtime.plan import digest, encode, require
from science.measurements.innovation import ledger

from . import cells, descriptors, search
from .model import NEIGHBORS, TYPE

BIRTH = [4, 8, 12, 16, 24, 32, 40, 72]
SURVIVE = [4, 6, 8, 12, 14, 16, 24, 28]
CALIBRATION = list(zip(BIRTH, [8, 12, 6, 28, 14, 4, 24, 16], strict=True))
STEPS = 12
WORK = STEPS * 256
DESIGN = {
    "version": "biosphere.curiosity.v1",
    "seeds": [41, 73, 101],
    "count": 24,
    "cohort": 4,
    "parents": 2,
    "tolerance": 0.12,
    "ticks": STEPS,
    "calibration": [list(v) for v in CALIBRATION],
    "initial": "fixed 16x16 periodic binary mask",
    "sampling": "every tick, including zero",
    "preprocessing": "symmetric difference over union and directed live contacts per 4 live sites, per mille",
    "fit": "centered cross-products from ticks 1-4 to tick 12",
    "axes": {
        "birth": {"kind": "categorical", "values": BIRTH},
        "survival": {"kind": "categorical", "values": SURVIVE},
    },
}
INITIAL = bytes(int(digest(["curiosity.initial", i])[:2], 16) < 70 for i in range(256))


def trajectory(worker, birth, survival):
    if worker:
        raw = subprocess.run(
            [worker, str(birth), str(survival), str(STEPS)],
            input=INITIAL,
            capture_output=True,
            timeout=10,
            check=True,
        ).stdout
        require(
            len(raw) == (STEPS + 1) * 256 and raw.startswith(INITIAL) and max(raw) <= 1,
            "invalid binary trajectory",
        )
        return [raw[i : i + 256] for i in range(0, len(raw), 256)]
    frames = [INITIAL]
    for _ in range(STEPS):
        old = frames[-1]
        frames.append(
            bytes(
                ((survival if old[j] else birth) >> sum(old[k] for k in ns)) & 1
                for j, ns in enumerate(NEIGHBORS)
            )
        )
    return frames


def features(frames):
    require(
        len(frames) == STEPS + 1 and all(len(f) == 256 and max(f) <= 1 for f in frames),
        "invalid feature window",
    )
    values = {}
    prior = {i for i, v in enumerate(frames[0]) if v}
    for t, frame in enumerate(frames[1:], 1):
        active = {i for i, v in enumerate(frame) if v}
        if t <= 4 or t == STEPS:
            contacts = sum(
                (i // 16 * 16 + (i + 1) % 16 in active) + ((i + 16) % 256 in active) for i in active
            )
            values[f"contact{t}"] = 1000 * contacts // max(1, 2 * len(active))
            values[f"change{t}"] = 1000 * len(active ^ prior) // max(1, len(active | prior))
        prior = active
    return values


def fit(training):
    columns = [f"{stat}{t}" for t in range(1, 5) for stat in ("change", "contact")]
    features = {}
    for axis in ("change", "contact"):
        y = [r[axis + str(STEPS)] for r in training.values()]
        weights = {}
        for column in columns:
            x = [r[column] for r in training.values()]
            weights[column] = len(x) * sum(a * b for a, b in zip(x, y, strict=True)) - sum(x) * sum(
                y
            )
        require(any(weights.values()), "inactive learned feature")
        features["latent_" + axis] = {"bias": 0, "weights": weights}
    return {"version": "cross_product.v1", "training_ids": sorted(training), "features": features}


def census(frame):
    return Counter(
        TYPE[sum(frame[j] << bit for bit, j in enumerate(NEIGHBORS[i]))]
        for i, v in enumerate(frame)
        if v
    )


def innovations(frames, known):
    windows = [{"time": -1, "counts": dict.fromkeys(known, 1)}]
    windows.extend({"time": t, "counts": census(f)} for t, f in enumerate(frames))
    return [
        event["class"] for event in ledger(windows, 2)["births"] if event["status"] == "confirmed"
    ]


def appearance(frames, transform, known):
    base = transform(features(frames))
    controls = {}
    for kind, foreground, background in (
        ("original", 255, 0),
        ("recolored", 81, 0),
        ("background", 255, 31),
        ("rotated", 255, 0),
    ):
        pixels = [
            bytes(
                foreground
                if frame[(15 - i % 16) * 16 + i // 16 if kind == "rotated" else i]
                else background
                for i in range(256)
            )
            for frame in frames
        ]
        decoded = [bytes(v == foreground for v in image) for image in pixels]
        embedding = transform(features(decoded))
        require(embedding == base, "appearance changed behavioral features")
        confirmed = innovations(decoded, known)
        controls[kind] = {
            "pixels": sha256(b"".join(pixels)).hexdigest(),
            "features": embedding,
            "distance": math.dist(list(embedding.values()), list(base.values())),
            "confirmed_types": confirmed,
            "scientific_innovation": bool(confirmed),
        }
    return controls


def run_arm(worker, seed, method, definition, context, known):
    spec = {k: DESIGN[k] for k in ("count", "cohort", "axes")}
    spec.update(method=method, objective="change12", seed=seed)
    descriptor = definition["descriptor"]
    model = definition["model"]
    project = cells.projector(model, model["features"].keys())
    scale = descriptors.fit(descriptor)
    if method == "curiosity":
        spec.update(descriptor=descriptor, parents=DESIGN["parents"], tolerance=DESIGN["tolerance"])
    engine = search.Search(spec)
    prior = {}
    goals = []
    while not engine.stop:
        batch = engine.propose(engine.width, context)
        cohort = batch[0]["cohort"]
        goal = search.target(seed, cohort, descriptor, scale) if cohort else None
        results = []
        attempts = {}
        points = {}
        for item in batch:
            key = item["id"]
            values = item["values"]
            frames = trajectory(worker, values["birth"], values["survival"])
            raw = features(frames)
            outputs = {**raw, **project(raw), "confirmed_types": len(innovations(frames, known))}
            results.append(
                {
                    "id": key,
                    "validity": {"complete": True},
                    "outcomes": outputs,
                    "uncertainty": {},
                    "costs": {"site_updates": WORK},
                    "evidence": [sha256(b"".join(frames)).hexdigest()],
                }
            )
            points[key] = descriptors.normalize(outputs, scale)
            if goal:
                attempts[key] = search.progress(
                    points[key], goal, prior, item["parent"], DESIGN["tolerance"]
                )
        decision = engine.observe(results)
        if goal:
            if method == "curiosity":
                require(
                    decision["target"] == goal and decision["attempts"] == attempts,
                    "goal replay mismatch",
                )
            best = min(r["distance"] for r in attempts.values())
            goals.append(
                {
                    "cohort": cohort,
                    "target": goal,
                    "attempts": attempts,
                    "best": best,
                    "hit": best <= DESIGN["tolerance"],
                }
            )
        prior.update(points)
    state = engine.save_state()
    require(engine.stop == "exhausted", "incomplete comparison")
    cohorts = [r["results"] for r in state["rounds"]]
    archive = cells.build(definition, engine.objective, cohorts)
    return {
        "search": state,
        "archive": archive,
        "goals": goals,
        "hits": sum(g["hit"] for g in goals),
        "updates": sum(r["costs"]["site_updates"] for batch in cohorts for r in batch),
    }


def evaluate(worker=None):
    calibration = {}
    for b, s in CALIBRATION:
        calibration[f"b{b}s{s}"] = trajectory(worker, b, s)
    training = {k: features(v) for k, v in calibration.items()}
    model = fit(training)
    transform = cells.projector(model, model["features"].keys())
    descriptor = {
        "version": "rule_motion.v1",
        "training": {k: transform(r) for k, r in training.items()},
    }
    definition = {
        "descriptor": descriptor,
        "model": model,
        "bins": {k: [0, 0.25, 0.5, 0.75, 1] for k in model["features"]},
    }
    context = {
        "model": digest(model),
        "initial": sha256(INITIAL).hexdigest(),
        "design": digest(DESIGN),
    }
    known = sorted(set().union(*(set(census(f)) for f in calibration["b8s12"])))
    blocks = []
    for seed in DESIGN["seeds"]:
        arms = {
            m: run_arm(worker, seed, m, definition, context, known) for m in ("curiosity", "random")
        }
        a, b = arms.values()
        require(
            a["updates"] == b["updates"]
            and [g["target"] for g in a["goals"]] == [g["target"] for g in b["goals"]],
            "unmatched search",
        )
        blocks.append({"seed": seed, "arms": arms, "hit_difference": a["hits"] - b["hits"]})
    return {
        "design": DESIGN,
        "context": context,
        "training": training,
        "model": model,
        "calibration_updates": WORK * len(training),
        "structural_reference": "b8s12 all ticks, two subsequent confirmations",
        "reference_types": known,
        "controls": appearance(calibration["b8s12"], transform, known),
        "blocks": blocks,
    }


def verify(report):
    require(encode(report) == encode(evaluate()), "curiosity replay mismatch")
