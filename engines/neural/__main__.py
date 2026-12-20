"""Run or audit the E09 delayed-cue study and replay learning checkpoints."""

import argparse
import subprocess
from pathlib import Path

from .study import load, replay, run, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "verify", "replay"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--bin", type=Path, default=Path("build/cpu-dev"))
    args = parser.parse_args()
    worker = args.bin / "biosphere-neural"
    try:
        if args.action == "replay":
            suffix = replay(load(args.path), worker)
            print(f"Matched {len(suffix['after_B'])} continuations through episode 128")
            return
        summary = run(args.path, worker) if args.action == "run" else verify(args.path)
    except (ValueError, KeyError, OSError, TypeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print("Correct responses per task out of", summary["per_task_per_arm"])
    print("arm              A after A   A after B   B after B   B lesion    B repair   B sham")
    for name, group in summary["arms"].items():
        q = group["scores"]
        print(
            f"{name:16} {q['after_A']['A']:9} {q['after_B']['A']:11} {q['after_B']['B']:11} "
            f"{q['lesion']['B']:10} {q['repaired']['B']:11} {q['sham_repaired']['B']:8}"
        )


if __name__ == "__main__":
    main()
