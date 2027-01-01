"""Evaluate the NeuroLab Apple profile from E02 exchange receipts."""

import argparse
import contextlib
import io
import itertools
import json
import sys
from pathlib import Path

import e02


def evaluate(paths):
    # Keep the v1 harness byte-identical. Its digest is part of every export.
    with contextlib.redirect_stdout(io.StringIO()):
        matrix = e02.matrix(paths)
    required = {
        f"{src}/{dst}/{world}"
        for src, dst, world in itertools.product(
            ("cpu", "metal"), ("cpu", "metal"), ("L1", "F1", "H1")
        )
    }
    cases = matrix["cases"]
    statuses = {key: cases[key]["status"] for key in sorted(required)}
    return {
        "profile": "apple-e02-v1",
        "exchange_profile": e02.profile(),
        "required": statuses,
        "deferred": sorted(cases.keys() - required),
        "historical_totals": matrix["totals"],
        "passed": all(value == "passed" for value in statuses.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", nargs="+", type=Path)
    try:
        result = evaluate(parser.parse_args().receipts)
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        sys.exit(f"Invalid E02 evidence in Apple profile ({exc})")
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 2)
