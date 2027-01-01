"""Measure two Gray–Scott workers under the same CLI, minimal loop and recipe."""

import argparse
import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path

from grids import conditions, metadata, spread
from overhead import pair, recipe, validate

ARMS = ["baseline", "candidate"]
SCHEMA = "biosphere.field-compare.v1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(point):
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
            validate(run, "field", point["backend"], 256)
            if run["outputs"] != reference or run["order"] != (
                ["campaign", "minimal"] if i // 2 % 2 else ["minimal", "campaign"]
            ):
                raise ValueError("field endpoint, device or loop order mismatch")
            if i >= 2:
                overhead[arm].append(100 * (run["campaign_ns"] / run["minimal_ns"] - 1))
        if i >= 2:
            change.append(
                100 * (row["candidate"]["campaign_ns"] / row["baseline"]["campaign_ns"] - 1)
            )
    return {
        "campaign_change_pct": spread(change),
        "overhead_pct": {k: spread(v) for k, v in overhead.items()},
    }


def measure(paths, backend):
    suffix = "" if backend == "cpu" else "-" + backend
    worker = "biosphere-field" + suffix
    minimal = "minimal-field" + suffix
    current = paths["candidate"]
    doc = recipe(current, "field", backend, False)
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
                row[arm] = pair(root / arm, "field", backend, doc, i // 2 % 2)
            point["pairs"].append(row)
    point["summary"] = summarize(point)
    return point


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in (*ARMS, "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--accelerator", choices=["metal", "rocm", "cuda"])
    args = parser.parse_args()
    paths = {key: getattr(args, key).resolve() for key in ARMS}
    report = metadata(paths["candidate"], args.accelerator, SCHEMA)
    old = metadata(paths["baseline"], args.accelerator, SCHEMA)
    if any(old[k] != report[k] for k in ("build", "flags")):
        raise ValueError("build configuration mismatch")
    report["cli_sha256"] = digest(paths["candidate"] / "biosphere")
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for backend in filter(None, ["cpu", args.accelerator]):
                point = measure(paths, backend)
                report["points"].append(point)
                print(backend, point["summary"], flush=True)
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
