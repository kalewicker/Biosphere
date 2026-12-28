"""B07. Synchronous SDL2 viewer against matched headless field/particle exchanges."""

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grids import conditions, metadata, spread

MODES = ["headless", "viewer"]
ORDER = [MODES if i % 2 == 0 else MODES[::-1] for i in range(8)]
STEPS = 180
PROFILE = {
    "grid": [128, 128],
    "particles": 256,
    "exchanges": STEPS,
    "particle_steps_per_exchange": 2,
    "field": "FP32",
    "particles_precision": "FP64",
    "window": [512, 512],
    "texture_bytes": 65536,
    "field_bytes_each_way": 131072,
    "order": ORDER,
    "ledger_columns": [
        "deposits",
        "withdrawals",
        "contested_cells",
        "delivered",
        "loaded",
        "settlement_residual",
        "total_residual",
    ],
}


def require(ok):
    if not ok:
        raise ValueError("invalid B07 measurements or divergent trajectory")


def summarize(point):
    ledger = point["ledger"]
    require(len(ledger) == STEPS and ledger[0][2] > 0)
    previous = 0
    for i, (deposits, withdrawals, contested, delivered, loaded, local, total) in enumerate(ledger):
        require(
            deposits == (256 if i else 0)
            and withdrawals == 256
            and 0 <= contested <= 128
            and delivered == previous
            and 0 < loaded <= 192
            and abs(local) <= 1e-4
            and abs(total) <= 0.01
        )
        previous = loaded
    result = {
        "transfers": spread([r[0] + r[1] for r in ledger]),
        "max_abs_settlement": max(abs(r[-2]) for r in ledger),
        "max_abs_total": max(abs(r[-1]) for r in ledger),
    }
    for mode in MODES:
        runs = point[mode]
        require(len(runs) == 8)
        for run in runs:
            frames = run["frame_ns"]
            require(
                run["trajectory"] == point["headless"][0]["trajectory"]
                and len(run["trajectory"]) == 64
                and run["initial"] == 8192
                and run["device"] == point["headless"][0]["device"]
                and run["renderer"] == runs[0]["renderer"]
                and bool(run["renderer"]) == (mode == "viewer")
                and len(run["compute_ns"]) == STEPS
                and min(run["compute_ns"]) > 0
                and (len(frames) == STEPS and min(frames) > 0 if mode == "viewer" else frames == [])
                and sum(run["compute_ns"]) + sum(frames) <= run["elapsed_ns"]
                and run["setup_ns"] > 0
                and run["wall_ns"] >= run["setup_ns"] + run["elapsed_ns"]
            )
        result[mode] = {
            "ns_per_exchange": spread([r["elapsed_ns"] / STEPS for r in runs[2:]]),
            "compute_ns": spread([sum(r["compute_ns"]) / STEPS for r in runs[2:]]),
        }
    frames = sorted(t for r in point["viewer"][2:] for t in r["frame_ns"])
    result["frame_ns"] = {
        **spread(frames),
        **{f"p{p}": frames[math.ceil(len(frames) * p / 100) - 1] for p in (95, 99)},
    }
    result["elapsed_ratio"] = spread(
        [
            b["elapsed_ns"] / a["elapsed_ns"]
            for a, b in zip(point["headless"][2:], point["viewer"][2:])
        ]
    )
    return result


def verify(report):
    require(report["schema"] == "biosphere.coupled.v1" and report["profile"] == PROFILE)
    require(
        [p["backend"] for p in report["points"]]
        == ["cpu"] + ([report["accelerator"]] if report["accelerator"] else [])
    )
    for p in report["points"]:
        require(p["summary"] == summarize(p))
        reference = p["reference"]
        require(
            reference["backend"] == p["backend"]
            and reference["trajectory"] == p["headless"][0]["trajectory"]
            and 0 <= reference["max_field_error"] <= 1e-5
            and 0 <= reference["max_cargo_error"] <= 1e-5
        )
        for a, b in zip(report["points"][0]["ledger"], p["ledger"], strict=True):
            require(a[:3] == b[:3] and max(abs(a[i] - b[i]) for i in (3, 4)) <= 256e-5)


def compare(report, prior):
    verify(prior)
    require(
        prior["status"] == "complete"
        and all(report[k] == prior[k] for k in ("cpu", "os", "machine", "accelerator"))
    )
    alerts = []
    for p, q in zip(report["points"], prior["points"], strict=True):
        for mode in MODES:
            require(all(p[mode][0][k] == q[mode][0][k] for k in ("device", "renderer")))
            for metric in ("ns_per_exchange", "compute_ns"):
                if (
                    p["summary"][mode][metric]["median"]
                    > 1.1 * q["summary"][mode][metric]["median"]
                ):
                    alerts.append([p["backend"], mode, metric])
        if p["summary"]["frame_ns"]["p95"] > 1.1 * q["summary"]["frame_ns"]["p95"]:
            alerts.append([p["backend"], "viewer", "p95"])
    return alerts


def measure(binary, point, mode):
    start = time.perf_counter_ns()
    run = json.loads(subprocess.check_output([binary, point["backend"], mode], timeout=90))
    run["wall_ns"] = time.perf_counter_ns() - start
    rows = run.pop("rows")
    ledger = [r[2:] for r in rows]
    require(point.setdefault("ledger", ledger) == ledger)
    run["compute_ns"] = [r[0] for r in rows]
    run["frame_ns"] = [r[1] for r in rows if r[1]]
    point[mode].append(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    report = metadata(args.directory, args.accelerator, "biosphere.coupled.v1")
    report.update(profile=PROFILE, investigate=None)
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for backend in filter(None, ("cpu", args.accelerator)):
                binary = args.directory / (
                    "biosphere-transport" + ("" if backend == "cpu" else "-" + backend)
                )
                point = {
                    "backend": backend,
                    "headless": [],
                    "viewer": [],
                    "binary": hashlib.sha256(binary.read_bytes()).hexdigest(),
                }
                report["points"].append(point)
                for i, order in enumerate(ORDER):
                    print(backend, i, order, flush=True)
                    for mode in order:
                        measure(binary, point, mode)
                point["summary"] = summarize(point)
                oracle = args.directory / (
                    "transport-reference" + ("" if backend == "cpu" else "-" + backend)
                )
                point["reference"] = json.loads(
                    subprocess.check_output([oracle, backend], timeout=90)
                )
            verify(report)
            if args.baseline:
                data = args.baseline.read_bytes()
                report["baseline_sha256"] = hashlib.sha256(data).hexdigest()
                report["investigate"] = compare(report, json.loads(data))
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            out.write(json.dumps(report, allow_nan=False) + "\n")
    if report["investigate"]:
        raise SystemExit("investigate B07 timing regression before release")


if __name__ == "__main__":
    main()
