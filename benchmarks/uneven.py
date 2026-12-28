"""B08 CPU benchmark for uneven VM instruction and sparse neural populations."""

import argparse
import hashlib
import itertools
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grids import conditions, metadata, spread

MODELS = ("vm", "neural")
SCHEDULES = ("serial", "blocked", "striped")
ORDER = [list(s) for s in (SCHEDULES, SCHEDULES, *itertools.permutations(SCHEDULES))]
N = 1025
LENGTH = 256
PROFILE = {
    "instances": N,
    "heavy_prefix": 256,
    "sequence_length": LENGTH,
    "order": ORDER,
    "neural_precision": "FP64",
    "neural_delay": 2,
    "vm_quantum": 128,
    "vm_symbol_bits": 8,
}
EXPECTED = hashlib.sha256(
    bytes((37 * i + 17 * j + 3 * j * j) % 251 < 125 for i in range(N) for j in range(LENGTH))
).hexdigest()


def require(ok):
    if not ok:
        raise ValueError("invalid B08 profile, sequence, work or timing")


def work(model, schedule):
    totals = [0] * (1 if schedule == "serial" else 4)
    for i in range(N):
        if schedule == "striped":
            slot = i % 4
        else:
            slot = ((i + 1) * len(totals) - 1) // N
        if model == "vm":
            totals[slot] += LENGTH * (127 if i < 256 else 5) - 1
        else:
            totals[slot] += (LENGTH + 3) * (64 if i < 256 else 1)
    return totals


def imbalance(values):
    return max(values) * len(values) / sum(values)


def validate(row, model, schedule):
    expected = work(model, schedule)
    delays = 0 if model == "vm" else 3 * 8 * (N + 256 * 64 + N - 256)
    require(
        row["work"] == expected
        and len(row["worker_ns"]) == len(expected)
        and min(row["worker_ns"]) > 0
        and max(row["worker_ns"]) <= row["elapsed_ns"]
        and row["setup_ns"] > 0
        and row["setup_ns"] + row["elapsed_ns"] <= row["wall_ns"]
        and row["correct"] == N * LENGTH
        and row["sequence"] == EXPECTED
        and row["delay_bytes"] == delays
        and row["model_bytes"] > delays
        and row["peak_rss_bytes"] > 0
    )


def summarize(point, serial):
    runs = point["runs"]
    require(len(runs) == len(serial) == 8)
    for row in runs:
        validate(row, point["model"], point["schedule"])
        require(row["model_bytes"] == serial[0]["model_bytes"])
    timed = runs[2:]
    return {
        "work_s": spread([sum(r["work"]) * 1e9 / r["elapsed_ns"] for r in timed]),
        "symbols_s": spread([N * LENGTH * 1e9 / r["elapsed_ns"] for r in timed]),
        "paired_speedup": spread(
            [s["elapsed_ns"] / r["elapsed_ns"] for s, r in zip(serial[2:], timed)]
        ),
        "worker_time_max_mean": spread([imbalance(r["worker_ns"]) for r in timed]),
        "work_max_mean": imbalance(timed[0]["work"]),
        "peak_rss_bytes": spread([r["peak_rss_bytes"] for r in timed]),
        "accuracy": sum(r["correct"] for r in timed) / (N * LENGTH * len(timed)),
    }


def verify(report):
    require(
        report["schema"] == "biosphere.uneven.v1"
        and report["profile"] == PROFILE
        and report["accelerator"] is None
        and [(p["model"], p["schedule"]) for p in report["points"]]
        == list(itertools.product(MODELS, SCHEDULES))
    )
    for point in report["points"]:
        if point["schedule"] == "serial":
            serial = point["runs"]
        require(summarize(point, serial) == point["summary"])


def regressions(report, baseline):
    verify(report)
    verify(baseline)
    require(
        baseline["status"] == "complete"
        and report["cpu"] not in ("unknown", "")
        and all(report[k] == baseline[k] for k in ("cpu", "machine", "os"))
    )
    return [
        [p["model"], p["schedule"]]
        for p, b in zip(report["points"], baseline["points"], strict=True)
        if p["summary"]["work_s"]["median"] < 0.9 * b["summary"]["work_s"]["median"]
    ]


def measure(binary, model, schedule):
    start = time.perf_counter_ns()
    raw = subprocess.check_output([binary, model, schedule], timeout=120)
    wall = time.perf_counter_ns() - start
    row = json.loads(raw)
    row["wall_ns"] = wall
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    binary = args.directory / "biosphere-uneven"
    report = metadata(args.directory, None, "biosphere.uneven.v1")
    report.update(
        profile=PROFILE, binary=hashlib.sha256(binary.read_bytes()).hexdigest(), investigate=None
    )
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for model in MODELS:
                points = {s: {"model": model, "schedule": s, "runs": []} for s in SCHEDULES}
                report["points"].extend(points.values())
                for i, order in enumerate(ORDER):
                    print(model, i, order, flush=True)
                    for schedule in order:
                        row = measure(binary, model, schedule)
                        points[schedule]["runs"].append(row)
                        validate(row, model, schedule)
                for p in points.values():
                    p["summary"] = summarize(p, points["serial"]["runs"])
            verify(report)
            if args.baseline:
                data = args.baseline.read_bytes()
                report["baseline_sha256"] = hashlib.sha256(data).hexdigest()
                report["investigate"] = regressions(report, json.loads(data))
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            out.write(json.dumps(report, allow_nan=False, indent=2) + "\n")
    if report["investigate"]:
        raise SystemExit("investigate B08 throughput regression before release")


if __name__ == "__main__":
    main()
