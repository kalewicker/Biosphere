"""MET12. Equal-work and elapsed-time projections of synchronous CPU worlds."""

import struct
import subprocess
import zlib
from bisect import bisect_right
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise

from runtime.plan import digest, encode, integer, require

N = 32
SIZE = N * N
LIMIT = 2048
BUDGET = 12_000_000
STEPS = 32
FRAME = struct.Struct("=qBB" + "128s" * 8)
MODELS = ("life", "field")
PROJECTIONS = ("primary", "sensitivity")
DESIGN = {
    "version": "biosphere.projection.v1",
    "question": "How do binary activity patterns persist and recover relative to equal-size spatial permutations?",
    "shape": [N, N],
    "boundary": "periodic",
    "observation": {
        "life": "B3/S23 live cell for both masks",
        "field": "Gray-Scott V >= 1/8 primary, V >= 1/16 sensitivity",
        "field_active": [0.5, 0.25],
        "field_background": [1, 0],
        "rates": [0.16, 0.08, 0.035, 0.065],
    },
    "unit": "one binary site at one observation",
    "work": "one committed site update per arm, independent of arithmetic count",
    "work_ticks": STEPS,
    "tick_cap": LIMIT,
    "wall_ns": BUDGET,
    "clock": "steady clock, four synchronous trajectories plus projection and state equality",
    "sampling": "last complete batch at each of 32 equal intervals, including opening state",
    "control": "same deterministic site permutation for reference and perturbation",
    "perturbation": "activate one initially empty site",
    "invariances": [
        "threshold-preserving state changes for mask scores",
        "common torus translations except compression",
    ],
    "incomparable": {
        "chemical_concentration": "Life lacks concentration channels",
        "material_lineage": "an occupied site does not identify a material constituent",
        "exact_recovery": "binary occupancy discards FP32 differences",
        "physical_time": "no shared physical clock calibration",
        "arithmetic_work": "different stencils and per-site operations",
    },
    "encoding": "row-major, low bit first, zlib level 9",
    "recovery": "first post-edit sample with identical masks through the end, null if censored",
    "scope": "one constructed pair per world, descriptive only",
}


def seeds():
    active = {y * N + x for y in range(4, 10) for x in range(4, 10)}
    active.update(y * N + x for y in range(19, 24) for x in range(18, 23))
    active.update([19 + 5 * N, 20 + 6 * N, 18 + 7 * N, 19 + 7 * N, 20 + 7 * N])
    changed = active | {0}
    order = sorted(range(SIZE), key=lambda i: digest([DESIGN["version"], "null", i]))
    masks = [active, changed, *[{order[i] for i in group} for group in (active, changed)]]
    return [bytes(int(i in group) for i in range(SIZE)) for group in masks]


def capture(worker, kind, inputs, steps=0):
    raw = subprocess.run(
        [worker, kind, str(steps)],
        input=b"".join(inputs),
        capture_output=True,
        timeout=30,
        check=True,
    ).stdout
    require(
        len(raw) % FRAME.size == 0 and STEPS + 1 <= len(raw) // FRAME.size <= LIMIT + 1,
        "invalid projection length",
    )
    frames = list(FRAME.iter_unpack(raw))
    require(not steps or len(frames) == steps + 1, "incomplete replay")
    for i, seed in enumerate(inputs):
        expected = sum(bit << j for j, bit in enumerate(seed))
        require(
            all(int.from_bytes(m, "little") == expected for m in frames[0][3 + 2 * i : 5 + 2 * i]),
            "initial projection mismatch",
        )
    require(frames[0][1:3] == (0, 0), "missing perturbation")
    return frames


def schedule(times, mode):
    require(
        isinstance(times, list) and STEPS < len(times) <= LIMIT + 1 and times[0] == 0,
        "invalid clock history",
    )
    for j, t in enumerate(times):
        integer(t, 0, 2**63 - 1)
        require(not j or t >= times[j - 1], "nonmonotone clock")
    require(len(times) == LIMIT + 1 or times[-1] > BUDGET, "unfinished wall sample")
    require(
        len(times) == STEPS + 1 or times[-2] <= BUDGET, "late completion after stopping boundary"
    )
    if mode == "work":
        return list(range(STEPS + 1))
    if times[-1] <= BUDGET or times[1] > BUDGET:
        return None
    return [bisect_right(times, i * BUDGET // STEPS) - 1 for i in range(STEPS + 1)]


def vector(frames, arm, p):
    offset = 3 + 4 * arm + p
    masks = [row[offset] for row in frames]
    active = [int.from_bytes(m, "little") for m in masks]
    changed = sum((a ^ b).bit_count() for a, b in pairwise(active))
    retained = active[0]
    for m in active[1:]:
        retained &= m
    distances = [
        (a ^ int.from_bytes(row[offset + 2], "little")).bit_count()
        for a, row in zip(active, frames, strict=True)
    ]
    require(distances[0] == 1 and active[0], "invalid opening contrast")
    raw = b"".join(masks)
    exact = [bool(row[1 + arm]) for row in frames]
    require(
        all(not same or not distance for same, distance in zip(exact, distances, strict=True)),
        "inconsistent recovery",
    )
    return {
        "turnover": str(Fraction(changed, (len(active) - 1) * SIZE)),
        "persistent_fraction": str(Fraction(retained.bit_count(), active[0].bit_count())),
        "compressed_fraction": str(Fraction(len(zlib.compress(raw, 9)), len(raw))),
        "active_counts": [x.bit_count() for x in active],
        "perturbation_hamming": distances,
        "recovery_sample": next((j for j in range(1, len(active)) if not any(distances[j:])), None),
        "exact_state_recovery_sample": next((j for j, equal in enumerate(exact) if equal), None),
        "activity_sha256": sha256(raw).hexdigest(),
    }


def contrast(left, right):
    delta = {
        k: str(Fraction(left[k]) - Fraction(right[k]))
        for k in ("turnover", "persistent_fraction", "compressed_fraction")
    }
    a, b = left["recovery_sample"], right["recovery_sample"]
    delta["recovery_sample"] = None if a is None or b is None else a - b
    return delta


def compare(runs, mode):
    left, right = (runs[k][mode] for k in MODELS)
    if any(r["status"] != "measured" for r in (left, right)):
        return {"status": "unavailable", "reason": "unmatched budget"}
    return {
        "status": "measured",
        "life_minus_field": {
            p: {
                arm: contrast(left["projections"][p][arm], right["projections"][p][arm])
                for arm in ("structured", "permuted")
            }
            for p in PROJECTIONS
        },
    }


def summarize(frames, times, mode):
    indices = schedule(times, mode)
    if indices is None:
        return {
            "status": "unavailable",
            "reason": "tick cap or no completed update within deadline",
        }
    selected = [frames[j] for j in indices]
    results = {}
    for p, key in enumerate(PROJECTIONS):
        candidate, control = [vector(selected, i, p) for i in range(2)]
        results[key] = {
            "structured": candidate,
            "permuted": control,
            "structured_minus_permuted": contrast(candidate, control),
        }
    return {
        "status": "measured",
        "ticks": indices,
        "distinct_ticks": len(set(indices)),
        "elapsed_ns": times[indices[-1]],
        "site_updates": 4 * SIZE * indices[-1],
        "projections": results,
    }


def evaluate(binary, recorded=None):
    inputs = seeds()
    runs = {}
    for kind in MODELS:
        times = None if recorded is None else recorded[kind]
        if times is not None:
            schedule(times, "wall")
        frames = capture(
            binary / "biosphere-projection",
            kind,
            inputs,
            len(times) - 1 if times is not None else 0,
        )
        if times is None:
            times = [row[0] for row in frames]
        runs[kind] = {
            "clock_ns": times,
            "clock_sha256": digest(times),
            "trajectory_sha256": sha256(
                b"".join(bytes(row[1:3]) + b"".join(row[3:]) for row in frames)
            ).hexdigest(),
            "work": summarize(frames, times, "work"),
            "wall": summarize(frames, times, "wall"),
        }
    return {
        "design": DESIGN,
        "design_sha256": digest(DESIGN),
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "initial_active": [[j for j, x in enumerate(seed) if x] for seed in inputs],
        "runs": runs,
        "comparisons": {mode: compare(runs, mode) for mode in ("work", "wall")},
    }


def verify(binary, report):
    require(isinstance(report, dict) and isinstance(report.get("runs"), dict), "invalid comparison")
    clocks = {k: report["runs"][k]["clock_ns"] for k in MODELS}
    require(all(isinstance(t, list) for t in clocks.values()), "missing clocks")
    require(encode(report) == encode(evaluate(binary, clocks)), "projection replay mismatch")
