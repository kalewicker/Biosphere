"""Record repeatable SUB16 CPU observations and logical work for the twelve frozen recipes."""

import argparse
import hashlib
import json
import platform
import subprocess
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def capture(directory):
    cli = directory / "biosphere"
    data = json.loads(
        subprocess.check_output([cli, "project", "families", "--run", "all"], timeout=90)
    )
    if [r["id"] for r in data] != [f"SUB{i:02}" for i in range(1, 13)]:
        raise ValueError("incomplete CPU evidence")
    for r in data:
        if (
            r["backend"] != "cpu"
            or r.pop("expected") != r["observed"]
            or r.pop("null_expected") != r["null"]
            or not r["diagnostic"]
        ):
            raise ValueError(f"invalid CPU evidence {r['id']}")
        for view in ("view", "null_view"):
            rows = r[view].pop("rows")
            r[view]["row_count"] = len(rows)
            r[view]["rows_sha256"] = sha(
                json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            )
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--write", type=Path)
    dest.add_argument("--compare", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    schema = "biosphere.family-cpu.v2"
    cases = capture(directory)
    if args.compare:
        old = json.loads(args.compare.read_bytes())
        if old["schema"] == "biosphere.family-cpu.v1":
            # Historical receipts predate the payload and trace plans.
            for case in cases:
                for arm in ("view", "null_view"):
                    del case[arm]["resources"]
            print("Comparing v1 observations only. Byte estimates excluded.")
        elif old["schema"] != schema:
            raise ValueError("unknown CPU family receipt")
        if old["cases"] != cases:
            raise ValueError("CPU family results differ")
        print("Twelve CPU families reproduced")
        return
    if cases != capture(directory):
        raise ValueError("CPU evidence changed between repetitions")
    runtime = directory / "project-runtime"
    files = [
        directory / ("biosphere" + suffix) for suffix in ("", "-life", "-field", "-hypergraph")
    ]
    files.extend(sorted(runtime.rglob("*.py")))
    receipt = {
        "schema": schema,
        "build": json.loads((directory / "build-info.json").read_bytes()),
        "host": platform.platform(),
        "programs_sha256": sha(
            json.dumps(
                {str(p.relative_to(directory)): sha(p.read_bytes()) for p in files}, sort_keys=True
            ).encode()
        ),
        "repetitions": 2,
        "cases": cases,
    }
    with args.write.open("x") as stream:
        stream.write(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
