"""B05. Matched Level 1 external and native Life campaigns, one serial queue."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grids import conditions, metadata, spread

ROOT = Path(__file__).resolve().parents[1]
CELLS = [[8, 6], [9, 7], [7, 8], [8, 8], [9, 8]]
ARMS = ("torus", "wall")
PROFILES = ("external", "native")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def recipe(binary, profile, pairs=500):
    doc = json.loads(subprocess.check_output([binary, "plan", ROOT / "examples/life.yaml"]))[
        "recipe"
    ]
    doc["study"].update(id="batch_life", mode="diagnostic")
    doc["replication"]["seeds"] = list(range(1, pairs + 1))
    doc["execution"]["queue_order"] = "by_seed"
    doc["execution"]["budget_per_run"]["wall_seconds"] = 30
    if profile == "external":
        doc["model"] = {
            "engine": "biosphere.external.batch",
            "version": "0.1.0",
            "parameters": {"cells": CELLS, "boundary": "periodic"},
        }
        doc["execution"] = {
            k: v
            for k, v in doc["execution"].items()
            if k in ("backend", "placement", "max_workers", "queue_order")
        }
        doc["execution"].update(max_attempts=1, budget_per_run={"wall_seconds": 30})
        del doc["analysis"], doc["record"]
    else:
        doc["model"]["initial"]["cells"] = CELLS
        doc["execution"]["stop"]["at"] = 12
        doc["analysis"]["endpoints"][0]["at"] = 12
        doc["record"]["observations"][1]["every"] = 12
    return doc


def oracle(periodic):
    current = {tuple(row) for row in CELLS}
    counts = [len(current)]
    for _ in range(12):
        new = set()
        for x in range(11):
            for y in range(9):
                n = 0
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx or dy:
                            i, j = x + dx, y + dy
                            n += ((i % 11, j % 9) if periodic else (i, j)) in current
                if n == 3 or (n == 2 and (x, y) in current):
                    new.add((x, y))
        current = new
        counts.append(len(current))
    return counts


EXPECTED = {name: oracle(name == "torus") for name in ARMS}


def metrics(rows, wall, pairs):
    check(len(rows) == pairs * 2, "incomplete denominator")
    served = [0, 0]
    gap = end = idle = service = 0
    waits = []
    for i, (key, start, duration) in enumerate(rows):
        arm = int(key < 0)
        check(abs(key) == 1 + i // 2 and arm == i % 2, "unexpected dispatch order")
        check(start >= end and duration > 0, "overlapping service or invalid time")
        idle += start - end
        end = start + duration
        service += duration
        served[arm] += 1
        gap = max(gap, abs(served[0] - served[1]))
        if arm:
            waits.append(start - rows[i - 1][1])
    check(end <= wall, "dispatch outside campaign")
    return {
        "trials_min": len(rows) * 60e9 / wall,
        "service_ns": service,
        "scheduling_ns": idle,
        "scheduling_ns_per_trial": idle / len(rows),
        "outside_queue_ns": wall - end,
        "max_dispatch_imbalance": gap,
        "pair_launch_gap_ns": spread(waits),
        "completed_per_arm": served,
    }


def audit(folder, wall, pairs):
    summary = json.loads((folder / "reports/summary.json").read_bytes())
    n = pairs * 2
    check(
        all(summary[k] == n for k in ("planned", "started", "completed"))
        and all(summary[k] == 0 for k in ("failed", "pending", "retried", "failed_attempts")),
        "campaign outcomes",
    )
    rows = []
    session = summary["attempts"][0]["attempt_id"]
    for job, attempt in zip(summary["runs"], summary["attempts"], strict=True):
        check(
            attempt["selected"]
            and attempt["ordinal"] == 1
            and job["state"] == attempt["state"] == "completed"
            and job["run_id"] == attempt["run_id"]
            and job["seed"] == attempt["seed"],
            "attempt mismatch",
        )
        counts = EXPECTED[job["treatment"]]
        evidence = (folder / attempt["path"] / "output/evidence.json").read_bytes()
        check(
            hashlib.sha256(evidence).hexdigest() == attempt["evidence_sha256"]
            and json.loads(evidence)["counts"] == counts
            and job["value"] == attempt["value"] == counts[-1],
            "Life trajectory mismatch",
        )
        q = attempt["queue"]
        check(q["session"] == session, "multiple dispatch sessions")
        rows.append(
            [
                job["seed"] * (1 if job["treatment"] == "torus" else -1),
                q["dispatch_ns"],
                q["service_ns"],
            ]
        )
    size = files = 0
    for path, _, names in os.walk(folder):
        for name in names:
            size += (Path(path) / name).stat().st_size
            files += 1
    return {
        "wall_ns": wall,
        "output_bytes": size,
        "files": files,
        "rows": rows,
        "metrics": metrics(rows, wall, pairs),
    }


def run(directory, profile, doc, folder):
    folder.mkdir()
    source = folder / "recipe.json"
    source.write_text(json.dumps(doc))
    output = folder / "campaign"
    cmd = [directory / "biosphere", "run", source, output]
    if profile == "external":
        cmd.extend(["--engine", directory / "batch-life"])
    start = time.perf_counter_ns()
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=600)
    wall = time.perf_counter_ns() - start
    return audit(output, wall, len(doc["replication"]["seeds"]))


def summary(trials):
    check(len(trials) == 6, "expected six timed campaigns")
    return {
        key: spread([t["metrics"][key] if key in t["metrics"] else t[key] for t in trials])
        for key in (
            "trials_min",
            "scheduling_ns_per_trial",
            "service_ns",
            "outside_queue_ns",
            "max_dispatch_imbalance",
            "output_bytes",
            "files",
            "wall_ns",
        )
    }


def verify_measurements(report):
    check(
        report["schema"] == "biosphere.batch.v1"
        and report["counts"] == EXPECTED
        and report["columns"] == ["signed_seed", "dispatch_ns", "service_ns"]
        and report["order"] == [list(PROFILES), list(reversed(PROFILES))] * 4,
        "invalid B05 design",
    )
    for mode in PROFILES:
        entry = report["campaigns"][mode]
        for row in [entry["cold"], entry["warmup"], *entry["trials"]]:
            check(
                row["files"] >= 1000
                and row["output_bytes"] > 0
                and metrics(row["rows"], row["wall_ns"], 500) == row["metrics"],
                "invalid B05 observations",
            )
        check(summary(entry["trials"]) == entry["summary"], "invalid B05 summary")


def regressions(report, baseline):
    verify_measurements(report)
    verify_measurements(baseline)
    check(
        baseline["status"] == "complete"
        and report["cpu"] not in ("", "unknown")
        and all(
            report[k] == baseline[k]
            for k in ("schema", "cpu", "machine", "recipes", "counts", "order")
        ),
        "incompatible baseline",
    )
    losses = []
    for mode in PROFILES:
        old = summary(baseline["campaigns"][mode]["trials"])
        ratio = (
            report["campaigns"][mode]["summary"]["trials_min"]["median"]
            / old["trials_min"]["median"]
        )
        if ratio < 0.9:
            losses.append({"profile": mode, "loss_pct": 100 * (1 - ratio)})
    return losses


def encode(report):
    # Preserve searchable metadata while keeping the raw timing arrays compact.
    def lines(item):
        if isinstance(item, dict):
            return "{" + ",\n".join(json.dumps(k) + ":" + lines(v) for k, v in item.items()) + "}"
        if isinstance(item, list) and item and isinstance(item[0], dict):
            return "[" + ",\n".join(lines(v) for v in item) + "]"
        if isinstance(item, list) and item and isinstance(item[0], list):
            return (
                "[\n"
                + ",\n".join(json.dumps(v, separators=(",", ":"), allow_nan=False) for v in item)
                + "]"
            )
        return json.dumps(item, allow_nan=False)

    return lines(report) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    report = metadata(directory, None, "biosphere.batch.v1")
    del report["points"]
    report.update(
        counts=EXPECTED,
        recipes={},
        campaigns={},
        order=[],
        columns=["signed_seed", "dispatch_ns", "service_ns"],
    )
    report["binaries"] = {
        name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
        for name in ("biosphere", "batch-life", "biosphere-life")
    }
    docs = {mode: recipe(directory / "biosphere", mode) for mode in PROFILES}
    for mode, doc in docs.items():
        report["recipes"][mode] = hashlib.sha256(
            json.dumps(doc, sort_keys=True).encode()
        ).hexdigest()
        report["campaigns"][mode] = {"trials": []}
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for i in range(8):
                order = list(PROFILES if i % 2 == 0 else reversed(PROFILES))
                report["order"].append(order)
                for mode in order:
                    print(i, mode, flush=True)
                    with TemporaryDirectory(dir=args.output.parent) as temp:
                        sample = run(directory, mode, docs[mode], Path(temp) / mode)
                    entry = report["campaigns"][mode]
                    if i < 2:
                        entry[("cold", "warmup")[i]] = sample
                    else:
                        entry["trials"].append(sample)
                    print(sample["metrics"]["trials_min"], flush=True)
            for entry in report["campaigns"].values():
                entry["summary"] = summary(entry["trials"])
            verify_measurements(report)
            report["investigate"] = None
            if args.baseline:
                data = args.baseline.read_bytes()
                report["baseline_sha256"] = hashlib.sha256(data).hexdigest()
                report["investigate"] = regressions(report, json.loads(data))
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            out.write(encode(report))
    if report["investigate"]:
        raise SystemExit("throughput loss exceeds 10%, investigate before release")


if __name__ == "__main__":
    main()
