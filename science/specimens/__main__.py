"""Record E10, verify offline or replay standalone specimen cards."""

import argparse
import subprocess
from pathlib import Path

from .study import load, run, study, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "verify", "replay"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--bin", type=Path, default=Path("build/cpu-dev"))
    parser.add_argument(
        "--html", type=Path, help="write a standalone inspector during verification"
    )
    args = parser.parse_args()
    if args.html and args.action != "verify":
        parser.error("--html requires verify")
    try:
        if args.action == "replay":
            report = study(args.bin, load(args.path))["report"]
        elif args.action == "verify":
            report = verify(args.path, args.html)
        else:
            report = run(args.path, args.bin)
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print("Exact restored frames", report["exact_frames"])
    for name, result in report["detectors"].items():
        print(
            name,
            "detections",
            result["detections"],
            "splits",
            result["splits"],
            "merges",
            result["merges"],
            "gaps",
            result["gaps"],
        )
    for row in report["field"]:
        print(
            row["selector"],
            "halo",
            row["halo"],
            row["outcome"],
            "first loss",
            row["observed"]["first_loss"],
        )


if __name__ == "__main__":
    main()
