"""Compare fresh reconstruction of one frozen 4096-step field campaign."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from grids import conditions, metadata, spread
from overhead import recipe

ARMS = ["baseline", "candidate"]


def fingerprint(root):
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for folder in ("segments", "reports")
        for p in (root / folder).iterdir()
        if p.is_file()
    }
    if sum(k.startswith("segments/") for k in files) != 260 or "reports/summary.json" not in files:
        raise ValueError("missing reconstructed output")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def summarize(report):
    pairs = report["pairs"]
    if len(pairs) != 14:
        raise ValueError("incomplete comparison")
    for i, pair in enumerate(pairs):
        if pair["order"] != (ARMS[::-1] if i % 2 else ARMS):
            raise ValueError("invalid order")
        for arm in ARMS:
            if pair[arm]["ns"] <= 0 or pair[arm]["sha256"] != report["expected_sha256"]:
                raise ValueError("mismatched reconstruction")
    return {
        **{arm + "_ms": spread([p[arm]["ns"] / 1e6 for p in pairs[2:]]) for arm in ARMS},
        "change_pct": spread(
            [100 * (p["candidate"]["ns"] / p["baseline"]["ns"] - 1) for p in pairs[2:]]
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in [*ARMS, "output"]:
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    current = args.candidate.resolve()
    report = metadata(current, None, "biosphere.reindex-compare.v1")
    old = metadata(args.baseline, None, report["schema"])
    if any(old[k] != report[k] for k in ("build", "flags")):
        raise ValueError("build configuration mismatch")
    cli = {k: getattr(args, k).resolve() / "biosphere" for k in ARMS}
    report["binaries"] = {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in cli.items()}
    report["pairs"] = []
    del report["points"]
    start = time.perf_counter_ns()
    with args.output.open("x") as out, tempfile.TemporaryDirectory() as tmp:
        try:
            base = Path(tmp) / "recorded"
            study = Path(tmp) / "study.yaml"
            report["recipe"] = recipe(current, "field", "cpu", False, True)
            study.write_text(json.dumps(report["recipe"]))
            subprocess.run([cli["candidate"], "run", study, base], check=True, timeout=180)
            report["expected_sha256"] = fingerprint(base)
            for i in range(14):
                pair = {"order": ARMS[::-1] if i % 2 else ARMS}
                for arm in pair["order"]:
                    with tempfile.TemporaryDirectory(dir=tmp) as scratch:
                        root = Path(scratch)
                        for f in ("study.yaml", "study.lock.json"):
                            shutil.copy2(base / f, root / f)
                        shutil.copytree(base / "runs", root / "runs")
                        then = time.perf_counter_ns()
                        subprocess.run(
                            [cli[arm], "reindex", root],
                            check=True,
                            stdout=subprocess.DEVNULL,
                            timeout=60,
                        )
                        elapsed = time.perf_counter_ns() - then
                        pair[arm] = {"ns": elapsed, "sha256": fingerprint(root)}
                report["pairs"].append(pair)
            report["summary"] = summarize(report)
            report["status"] = "complete"
            print(report["summary"])
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
