"""Pair CLI launches with identical field workers, recipes and placement probes."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from field_compare import ARMS, digest
from grids import conditions, metadata, spread
from overhead import recipe

SCHEMA = "biosphere.campaign-startup.v1"


def summarize(point):
    rows = point["pairs"]
    if len(rows) != 14 or point["recipe"]["execution"]["stop"]["at"] != 8:
        raise ValueError("incomplete startup comparison")
    reference = rows[0]["baseline"]
    for i, row in enumerate(rows):
        if row["order"] != (ARMS[::-1] if i % 2 else ARMS):
            raise ValueError("incorrect CLI order")
        for arm in ARMS:
            sample = row[arm]
            if point.get("prepared"):
                expected = (
                    "metal.v1" if arm == "candidate" and point["backend"] == "metal" else None
                )
                if "handoff" not in sample or sample["handoff"] != expected:
                    raise ValueError("unexpected prepared worker")
            if any(type(sample[k]) is not int or sample[k] <= 0 for k in ("plan_ns", "run_ns")):
                raise ValueError("invalid duration")
            if any(sample[k] != reference[k] for k in ("device", "final", "placement")):
                raise ValueError("changed device, plan or endpoint")
    result = {}
    for stage in ("plan", "run"):
        key = stage + "_ns"
        result[stage + "_ms"] = {arm: spread([r[arm][key] / 1e6 for r in rows[2:]]) for arm in ARMS}
        result[stage + "_change_pct"] = spread(
            [100 * (r["candidate"][key] / r["baseline"][key] - 1) for r in rows[2:]]
        )
    return result


def measure(paths, backend, prepared=False):
    doc = recipe(paths["candidate"], "field", backend, True)
    worker = "biosphere-field" + ("" if backend == "cpu" else "-" + backend)
    binary = paths["candidate" if prepared else "baseline"] / worker
    point = {"backend": backend, "recipe": doc, "worker_sha256": digest(binary), "pairs": []}
    env = os.environ.copy()
    env.pop("BIOSPHERE_FIELD_TIMING", None)
    if prepared:
        point["prepared"] = True
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "study.yaml"
        source.write_text(json.dumps(doc))
        for arm, build in paths.items():
            (root / arm).mkdir()
            shutil.copy2(build / "biosphere", root / arm / "biosphere")
            shutil.copy2(binary, root / arm / worker)
        for i in range(14):
            row = {"order": ARMS[::-1] if i % 2 else ARMS}
            for arm in row["order"]:
                cli = root / arm / "biosphere"
                campaign = root / f"{arm}-{i}"
                start = time.perf_counter_ns()
                raw = subprocess.check_output([cli, "plan", source], env=env, timeout=60)
                plan_ns = time.perf_counter_ns() - start
                pin = json.loads(raw)["placement"]
                start = time.perf_counter_ns()
                subprocess.check_output([cli, "run", source, campaign], env=env, timeout=60)
                run_ns = time.perf_counter_ns() - start
                report = json.loads((campaign / "reports/summary.json").read_bytes())
                (trace,) = report["field"]
                (run,) = report["runs"]
                final = digest(campaign / run["source"] / "output/8.field")
                if (
                    pin != report["placement"]
                    or pin["binary_sha256"] != point["worker_sha256"]
                    or pin["backend"] != backend
                    or trace["dispatches"] != 8
                    or final != trace["sha256"]["8"]
                ):
                    raise ValueError("execution differs from plan")
                row[arm] = {
                    "plan_ns": plan_ns,
                    "run_ns": run_ns,
                    "device": pin["device"],
                    "final": final,
                    "placement": pin["sha256"],
                }
                if prepared:
                    execution = json.loads(
                        (campaign / run["source"] / "execution.json").read_bytes()
                    )
                    row[arm]["handoff"] = execution.get("prepared_worker")
            point["pairs"].append(row)
    point["summary"] = summarize(point)
    return point


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in (*ARMS, "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    parser.add_argument(
        "--prepared",
        action="store_true",
        help="use the new worker under both CLIs and verify Metal handoff",
    )
    args = parser.parse_args()
    if args.prepared and args.accelerator != "metal":
        parser.error("--prepared requires --accelerator metal")
    paths = {key: getattr(args, key).resolve() for key in ARMS}
    report = metadata(paths["candidate"], args.accelerator, SCHEMA)
    old = metadata(paths["baseline"], args.accelerator, SCHEMA)
    if any(old[k] != report[k] for k in ("build", "flags")):
        raise ValueError("incompatible builds")
    report["cli_sha256"] = {arm: digest(path / "biosphere") for arm, path in paths.items()}
    if len(set(report["cli_sha256"].values())) != 2:
        raise ValueError("identical CLIs")
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for backend in filter(None, ["cpu", args.accelerator]):
                point = measure(paths, backend, args.prepared)
                report["points"].append(point)
                print(backend, point["summary"], flush=True)
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
