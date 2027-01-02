"""Measure two Gray–Scott workers under the same CLI, minimal loop and recipe."""

import argparse
import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path

from grids import conditions, metadata, spread
from overhead import pair, recipe, validate, validate_phases

ARMS = ["baseline", "candidate"]
SCHEMA = "biosphere.field-compare.v1"
VALIDATION = "biosphere.field-validation.v1"
DEVICE = "biosphere.field-device-validation.v1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(point, timing=False):
    steps = 4096 if timing else 256
    if point["recipe"]["execution"]["stop"]["at"] != steps:
        raise ValueError("field comparison horizon mismatch")
    if point["workers"]["baseline"] == point["workers"]["candidate"]:
        raise ValueError("worker builds must differ")
    rows = point["pairs"]
    if len(rows) != 14:
        raise ValueError("expected cold, warmup and twelve measured pairs")
    reference = rows[0]["baseline"]["outputs"]
    change = []
    overhead = {arm: [] for arm in ARMS}
    for i, row in enumerate(rows):
        if row["order"] != (ARMS[::-1] if i % 2 else ARMS):
            raise ValueError("worker order mismatch")
        for arm in ARMS:
            run = row[arm]
            validate(run, "field", point["backend"], steps)
            validate_phases(run, timing)
            if run["outputs"] != reference or run["order"] != (
                ["campaign", "minimal"] if i // 2 % 2 else ["minimal", "campaign"]
            ):
                raise ValueError("field endpoint, device or loop order mismatch")
            if i >= 2 and not timing:
                overhead[arm].append(100 * (run["campaign_ns"] / run["minimal_ns"] - 1))
        if i >= 2:
            change.append(
                100 * (row["candidate"]["campaign_ns"] / row["baseline"]["campaign_ns"] - 1)
            )
    if timing:
        # Instrumented runs describe the validation phase only.
        measured = rows[2:]
        return {
            "validation_ms": {
                arm: spread([r[arm]["phases"]["validate_ns"] / 1e6 for r in measured])
                for arm in ARMS
            },
            "validation_change_pct": spread(
                [
                    100
                    * (
                        r["candidate"]["phases"]["validate_ns"]
                        / r["baseline"]["phases"]["validate_ns"]
                        - 1
                    )
                    for r in measured
                ]
            ),
        }
    return {
        "campaign_change_pct": spread(change),
        "overhead_pct": {k: spread(v) for k, v in overhead.items()},
    }


def device_summary(point):
    # Device validation runs during advance. A host-only timer would
    # incorrectly credit all work moved into the kernel as a saving.
    if point["backend"] != "metal":
        raise ValueError("expected Metal worker comparison")
    host = summarize(point, timing=True)
    rows = point["pairs"][2:]

    def elapsed(row, arm):
        phases = row[arm]["phases"]
        return phases["advance_ns"] + phases["validate_ns"]

    return {
        "host_validation_ms": host["validation_ms"],
        "checked_step_ms": {arm: spread([elapsed(row, arm) / 1e6 for row in rows]) for arm in ARMS},
        "checked_step_change_pct": spread(
            [100 * (elapsed(row, "candidate") / elapsed(row, "baseline") - 1) for row in rows]
        ),
    }


def measure(paths, backend, timing=False):
    suffix = "" if backend == "cpu" else "-" + backend
    worker = "biosphere-field" + suffix
    minimal = "minimal-field" + suffix
    current = paths["candidate"]
    doc = recipe(current, "field", backend, False, timing)
    point = {
        "backend": backend,
        "recipe": doc,
        "minimal_sha256": digest(current / minimal),
        "workers": {},
        "pairs": [],
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for arm, build in paths.items():
            folder = root / arm
            folder.mkdir()
            for name in ("biosphere", minimal):
                shutil.copy2(current / name, folder / name)
            shutil.copy2(build / worker, folder / worker)
            point["workers"][arm] = digest(folder / worker)
        for i in range(14):
            row = {"order": ARMS[::-1] if i % 2 else ARMS}
            for arm in row["order"]:
                row[arm] = pair(root / arm, "field", backend, doc, i // 2 % 2, timing=timing)
            point["pairs"].append(row)
    point["summary"] = summarize(point, timing)
    return point


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in (*ARMS, "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--accelerator", choices=["metal", "rocm", "cuda"])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--device-validation",
        action="store_true",
        help="compare combined Metal advance and validation over 4096 steps",
    )
    modes.add_argument(
        "--validation-timing",
        action="store_true",
        help="compare finite checks over 4096 steps with worker timers",
    )
    args = parser.parse_args()
    paths = {key: getattr(args, key).resolve() for key in ARMS}
    if args.device_validation and args.accelerator != "metal":
        parser.error("--device-validation requires --accelerator metal")
    schema = DEVICE if args.device_validation else VALIDATION if args.validation_timing else SCHEMA
    report = metadata(paths["candidate"], args.accelerator, schema)
    old = metadata(paths["baseline"], args.accelerator, schema)
    if any(old[k] != report[k] for k in ("build", "flags")):
        raise ValueError("build configuration mismatch")
    report["cli_sha256"] = digest(paths["candidate"] / "biosphere")
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            backends = (
                ["metal"] if args.device_validation else filter(None, ["cpu", args.accelerator])
            )
            for backend in backends:
                point = measure(paths, backend, args.validation_timing or args.device_validation)
                if args.device_validation:
                    point["summary"] = device_summary(point)
                report["points"].append(point)
                print(backend, point["summary"], flush=True)
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
