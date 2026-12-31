"""Record repeatable SUB16 observations and logical work for the twelve frozen recipes."""

import argparse
import hashlib
import json
import platform
import subprocess
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def capture(directory, backend):
    cli = directory / "biosphere"
    data = json.loads(
        subprocess.check_output(
            [cli, "project", "families", "--run", "all", "--backend", backend], timeout=90
        )
    )
    if [r["id"] for r in data] != [f"SUB{i:02}" for i in range(1, 13)]:
        raise ValueError("incomplete family evidence")
    return summarize(data, backend)


def summarize(data, backend):
    for r in data:
        if (
            r["backend"] != backend
            or r.pop("expected") != r["observed"]
            or r.pop("null_expected") != r["null"]
            or not r["diagnostic"]
        ):
            raise ValueError(f"invalid family evidence {r['id']}")
        for view in ("view", "null_view"):
            if backend != "cpu":
                placement = r[view]["placement"]
                limit = r[view]["resources"]["plan"]["buffers"]["device"]
                idle = r["id"] == "SUB06" and view == "null_view"
                if (
                    placement["backend"] != backend
                    or not 0 <= placement["device_buffer_bytes"] <= limit
                    or (placement["dispatches"] == 0) != idle
                    or (placement["device_buffer_bytes"] == 0) != idle
                ):
                    raise ValueError("invalid device evidence")
            rows = r[view].pop("rows")
            r[view]["row_count"] = len(rows)
            r[view]["rows_sha256"] = sha(
                json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            )
    return data


def programs(directory, backend):
    runtime = directory / "project-runtime"
    files = [
        directory / ("biosphere" + suffix) for suffix in ("", "-life", "-field", "-hypergraph")
    ]
    if backend != "cpu":
        files.extend(sorted(directory.glob(f"biosphere-*-{backend}")))
    files.extend(sorted(runtime.rglob("*.py")))
    return sha(
        json.dumps(
            {str(p.relative_to(directory)): sha(p.read_bytes()) for p in files}, sort_keys=True
        ).encode()
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--backend", choices=("cpu", "metal", "cuda", "rocm"), default="cpu")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--write", type=Path)
    dest.add_argument("--compare", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    backend = args.backend
    schema = "biosphere.family-cpu.v2" if backend == "cpu" else "biosphere.family-device.v1"
    cases = capture(directory, backend)
    if args.compare:
        old = json.loads(args.compare.read_bytes())
        if backend == "cpu" and old["schema"] == "biosphere.family-cpu.v1":
            # Historical receipts predate the payload and trace plans.
            for case in cases:
                for arm in ("view", "null_view"):
                    del case[arm]["resources"]
            print("Comparing v1 observations only. Byte estimates excluded.")
        elif old["schema"] != schema:
            raise ValueError("unknown family receipt")
        if old["cases"] != cases:
            raise ValueError("family results differ")
        print("Twelve families reproduced")
        return
    if cases != capture(directory, backend):
        raise ValueError("family evidence changed between repetitions")
    receipt = {
        "schema": schema,
        "build": json.loads((directory / "build-info.json").read_bytes()),
        "host": platform.platform(),
        "programs_sha256": programs(directory, backend),
        "repetitions": 2,
        "cases": cases,
    }
    with args.write.open("x") as stream:
        stream.write(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
