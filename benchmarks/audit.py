"""Read release evidence and observe CLI behavior on disposable Life studies.

This is an audit snapshot, not a certification test. A successful exit means
the probes finished. Read the recorded observations for unsupported behavior.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPTS = ROOT / "benchmarks/receipts"


def read(path):
    return json.loads(path.read_bytes())


def invoke(*args):
    return subprocess.run(args, check=False, capture_output=True, text=True, timeout=60)


def campaigns(cli, tmp):
    base = (ROOT / "examples/life.yaml").read_text()
    variants = {
        "stock": None,
        "same_treatment": ("compare: [torus, wall]", "compare: [torus, torus]"),
        "two_seeds": ("seeds: [17]", "seeds: [17, 18]"),
        "latest_only": ("keep: [initial, latest, pinned]", "keep: [latest]"),
    }
    observations = {}
    for name, change in variants.items():
        recipe = tmp / f"{name}.yaml"
        if change and base.count(change[0]) != 1:
            raise ValueError(f"fixture changed for {name}")
        text = base.replace(*change) if change else base
        if name == "latest_only":
            # Leave ticks 12 and 36 outside the recorded grid series.
            text = text.replace("every: 4, reducer: snapshot", "every: 8, reducer: snapshot")
        recipe.write_text(text)
        campaign = tmp / name
        proc = invoke(cli, "run", recipe, campaign)
        row = observations[name] = {"exit": proc.returncode, "created": campaign.exists()}
        if proc.returncode:
            if not change:
                proc.check_returncode()
            row["diagnostic"] = proc.stderr.strip().replace(str(tmp), "<scratch>")
            continue
        reports = campaign / "reports"
        doc = read(reports / "summary.json")
        requested = read(campaign / "study.lock.json")["recipe"]
        row.update(
            compare=requested["analysis"]["compare"],
            jobs=[[r["treatment"], r["seed"], r.get("value")] for r in doc["runs"]],
            comparison=doc.get("comparison"),
            comparisons=doc.get("comparisons", []),
        )
        if name == "stock":
            row.update(
                requested_outputs=requested["analysis"]["outputs"],
                report_files=sorted(p.name for p in reports.iterdir()),
            )
        if name == "latest_only":
            trace = doc["life"][0]
            output = campaign / doc["runs"][0]["source"] / "output"
            row.update(
                keep=requested["record"]["keep"],
                observed_frames=trace["frames"],
                checkpoints_on_disk=[
                    t for t in trace["checkpoints"] if (output / f"{t}.life").is_file()
                ],
            )
    isolated = tmp / "biosphere"
    shutil.copy2(cli, isolated)
    recipe = tmp / "stock.yaml"
    observations["missing_cpu_worker"] = {
        "plan_exit": invoke(isolated, "plan", recipe, "--dry-run").returncode,
        "run_exit": invoke(isolated, "run", recipe, tmp / "missing").returncode,
    }
    return observations


def matrix(directory, target):
    # Use the exchange verifier to recheck checkpoints and continuation frames.
    pairs = sorted(directory.glob("*-*.json"))
    subprocess.run(
        [sys.executable, ROOT / "benchmarks/e02.py", "matrix", target, *pairs],
        capture_output=True,
        check=True,
        timeout=60,
    )
    rebuilt = read(target)["payload"]
    if rebuilt != read(directory / "matrix.json")["payload"]:
        raise ValueError("matrix differs from reconstructed cases")
    return rebuilt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument(
        "--exchange", type=Path, help="fresh E02 case directory printed by verbose CTest"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        archived = matrix(RECEIPTS / "e02", tmp / "archive.json")
        mixed = read(RECEIPTS / "e11-mixed-partial.json")
        states = Counter((r["backend"], r["state"]) for r in mixed["trials"])
        data = {
            "cli_sha256": hashlib.sha256(args.cli.read_bytes()).hexdigest(),
            "life": campaigns(args.cli.resolve(), tmp),
            "archived_exchange": archived["totals"],
            "archived_mixed": {f"{b}/{s}": n for (b, s), n in states.items()},
        }
        if args.exchange:
            current = matrix(args.exchange, tmp / "current.json")
            data["local_exchange"] = {
                "totals": current["totals"],
                "same_case_records": current["cases"] == archived["cases"],
                "worker_sha256": {k: v["worker_sha256"] for k, v in current["workers"].items()},
                "changed_since_archive": sorted(
                    k
                    for k, v in current["workers"].items()
                    if k in archived["workers"]
                    and v["worker_sha256"] != archived["workers"][k]["worker_sha256"]
                ),
            }
        print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
