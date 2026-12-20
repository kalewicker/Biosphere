"""Run or verify the fixed E08 CPU fixture, or replay its portable checkpoint set."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .study import encode, load, publish, replay, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "verify", "replay"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--width", type=int, choices=[1, 2, 4], default=1)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=args.width) as pool:
        try:
            if args.action == "replay":
                print(encode(replay(load(args.path), pool)))
                return
            report = (publish if args.action == "run" else verify)(args.path, pool)
            print("arm              processed   transferred   deficit_closed   max_residual")
            for arm, r in report.items():
                print(
                    f"{arm:16} {r['processed']:9} {float(r['transferred']):13.3f} "
                    f"{float(r['deficit_closed']):>15.1%} {r['max_abs_residual']!s:>14}"
                )
        except (ValueError, KeyError, TypeError, OSError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
