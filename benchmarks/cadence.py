"""B06. Retain every scheduled Life generation and replay from the midpoint."""

import argparse
import hashlib
import itertools
import json
import struct
import subprocess
import sys
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grids import conditions, metadata, spread

PERIODS = (0, 128, 8)
STOP = 4096
ORDER = [list(p) for p in (PERIODS, PERIODS, *itertools.permutations(PERIODS))]


def sha(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache
def oracle():
    w, h = 127, 131
    live = {(1, 0), (2, 1), (0, 2), (1, 2), (2, 2)}
    live.update(
        (x + 62, y + 11) for x, y in itertools.product(range(4), repeat=2) if x // 2 == y // 2
    )
    counts = [len(live)]
    frames = {}
    for tick in range(1, STOP + 1):
        neighbors = Counter(
            ((x + i) % w, (y + j) % h)
            for x, y in live
            for i, j in itertools.product((-1, 0, 1), repeat=2)
            if i or j
        )
        live = {p for p, n in neighbors.items() if n == 3 or (n == 2 and p in live)}
        counts.append(len(live))
        if tick % 8 == 0:
            cells = bytearray(w * h)
            for x, y in live:
                cells[x + w * y] = 1
            frames[tick] = sha(struct.pack("<8sIIIQ", b"BSLIFE01", w, h, 1, tick) + cells)
    return counts, frames, sha(json.dumps(counts, separators=(",", ":")).encode())


def audit(root, period):
    counts, frames, _ = oracle()
    ticks = range(period, STOP + 1, period) if period else []
    files = list(root.iterdir())
    if len(files) != 2 * len(ticks):
        raise ValueError("wrong artifact count")
    for tick in ticks:
        entry = json.loads((root / f"{tick}.manifest.json").read_bytes())
        if (
            sha((root / f"{tick}.life").read_bytes()) != frames[tick]
            or entry["sha256"] != frames[tick]
            or entry["step"] != tick
            or entry["samples"] != counts[: tick + 1]
            or entry["sample_sha256"]
            != sha(json.dumps(entry["samples"], separators=(",", ":")).encode())
        ):
            raise ValueError(f"generation mismatch at {tick}")
    return sum(p.stat().st_size for p in files)


def invoke(binary, backend, period, root, restore=False):
    start = time.perf_counter_ns()
    result = subprocess.run(
        [binary, "--cadence-restore" if restore else "--cadence", backend, str(period), root],
        stdout=subprocess.PIPE,
        check=True,
        timeout=300,
    )
    wall = time.perf_counter_ns() - start
    return dict(json.loads(result.stdout), wall_ns=wall)


def trial(binary, backend, period, folder):
    with TemporaryDirectory(dir=folder) as temp:
        root = Path(temp) / "output"
        row = invoke(binary, backend, period, root)
        row["resume"] = invoke(binary, backend, period, root, True) if period else None
        row["artifact_bytes"] = audit(root, period)
        return row


def summarize(point, off):
    _, frames, samples = oracle()
    p = point["period"]
    runs = point["runs"]
    n = STOP // p if p else 0
    if len(runs) != 8 or len(off) != 8:
        raise ValueError("missing repetitions")
    for row in runs:
        if (
            bool(p) != (row["resume"] is not None)
            or row["artifact_bytes"] != runs[0]["artifact_bytes"]
            or (row["artifact_bytes"] <= n * (127 * 131 + 28) if p else row["artifact_bytes"] != 0)
        ):
            raise ValueError("invalid storage or resume")
        for resumed, r in enumerate([row, row["resume"]] if p else [row]):
            pauses = r["pauses_ns"]
            if (
                r["device"] != off[0]["device"]
                or r["steps"] != STOP // (1 + resumed)
                or r["samples_sha256"] != samples
                or r["final_sha256"] != frames[STOP]
                or len(pauses) != (0 if resumed else n)
                or any(t <= 0 for t in pauses)
                or sum(pauses) >= r["elapsed_ns"]
                or r["setup_ns"] <= 0
                or r["elapsed_ns"] + r["setup_ns"] > r["wall_ns"]
            ):
                raise ValueError("invalid measurement or replay")
    timed = runs[2:]
    return {
        "files": 2 * n,
        "artifact_bytes": runs[0]["artifact_bytes"],
        "ticks_s": spread([STOP * 1e9 / r["elapsed_ns"] for r in timed]),
        "loss_pct": spread(
            [100 * (1 - a["elapsed_ns"] / b["elapsed_ns"]) for a, b in zip(off[2:], timed)]
        ),
        "pause_ns": spread([t for r in timed for t in r["pauses_ns"]]) if p else None,
        "restore_ns": spread([r["resume"]["setup_ns"] for r in timed]) if p else None,
    }


def verify(report):
    result = {}
    if (
        report["order"] != ORDER
        or report["schema"] != "biosphere.cadence.v1"
        or report["grid"] != [127, 131]
        or report["precision"] != "uint8"
        or report["accelerator"] not in (None, "metal", "cuda", "rocm")
    ):
        raise ValueError("wrong profile")
    backends = ["cpu"] + ([report["accelerator"]] if report["accelerator"] else [])
    if [(p["backend"], p["period"]) for p in report["points"]] != list(
        itertools.product(backends, PERIODS)
    ):
        raise ValueError("incomplete matrix")
    for point in report["points"]:
        if point["period"] == 0:
            off = point["runs"]
        stats = summarize(point, off)
        if point["summary"] != stats:
            raise ValueError("summary mismatch")
        result[(point["backend"], point["period"], off[0]["device"])] = stats
    return result


def regressions(report, baseline):
    current, old = verify(report), verify(baseline)
    if (
        baseline["status"] != "complete"
        or current.keys() != old.keys()
        or any(report[k] != baseline[k] for k in ("machine", "cpu", "os"))
    ):
        raise ValueError("unmatched B06 baseline")
    alerts = []
    for key, stats in current.items():
        for metric in ("ticks_s", "restore_ns", "pause_ns"):
            if stats[metric]:
                ratio = stats[metric]["median"] / old[key][metric]["median"]
                regressed = ratio < 0.9 if metric == "ticks_s" else ratio > 1.1
                if regressed:
                    alerts.append([*key, metric, ratio])
    return alerts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--accelerator", choices=("metal", "cuda", "rocm"))
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    report = metadata(args.directory, args.accelerator, "biosphere.cadence.v1")
    report.update(order=ORDER, binaries={}, investigate=None, grid=[127, 131], precision="uint8")
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            oracle()
            for backend in filter(None, ("cpu", args.accelerator)):
                binary = args.directory / (
                    "biosphere-life" + ("-" + backend if backend != "cpu" else "")
                )
                report["binaries"][backend] = sha(binary.read_bytes())
                points = {p: {"backend": backend, "period": p, "runs": []} for p in PERIODS}
                report["points"].extend(points.values())
                for i, order in enumerate(ORDER):
                    print(backend, i, order, flush=True)
                    for p in order:
                        points[p]["runs"].append(trial(binary, backend, p, args.output.parent))
                for point in points.values():
                    point["summary"] = summarize(point, points[0]["runs"])
            verify(report)
            if args.baseline:
                data = args.baseline.read_bytes()
                report["baseline_sha256"] = sha(data)
                report["investigate"] = regressions(report, json.loads(data))
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            out.write(json.dumps(report, allow_nan=False) + "\n")
    if report["investigate"]:
        raise SystemExit("investigate B06 regression before release")


if __name__ == "__main__":
    main()
