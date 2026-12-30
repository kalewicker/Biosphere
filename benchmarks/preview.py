"""REN09. Four independent processes with the same 1024² solver and a concurrent field."""

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
from bisect import bisect_left
from itertools import pairwise
from pathlib import Path

MODES = ("none", "local", "slow", "export")
SIZE = 1024 * 1024


def require(value):
    if not value:
        raise ValueError("Inconsistent preview telemetry")


def p95(values, missing=0):
    rank = math.ceil(0.95 * (len(values) + missing))
    return sorted(values)[rank - 1] / 1e6 if 0 < rank <= len(values) else None


def summarize(row, steps):
    mode = row["mode"]
    commits = row["commits_ns"]
    frames = row["frames"]
    view = mode in ("local", "slow")
    require(
        len(commits) == steps
        and sorted(set(commits)) == commits
        and commits[-1] <= row["elapsed_ns"]
    )
    require(row["background_steps"] > 0 and row["host_peak_bytes"] > 0)
    require(len(frames) + row["producer_skips"] == row["offered"])
    require(bool(frames) == (mode != "none") and bool(row["renderer"]) == view)
    last = 0
    last_tick = 0
    for tick, begin, end in frames:
        require(
            last_tick < tick <= steps
            and max(commits[tick - 1], last) <= begin <= end <= row["elapsed_ns"]
        )
        last_tick, last = tick, end
    presentations = {end for _, _, end in frames}
    inputs = row["input_ns"]
    issued = row["issued_ns"]
    require(bool(issued) == view and sorted(set(issued)) == issued)
    unacked = len(issued) - len(inputs)
    require(unacked >= 0 and bool(inputs) == view)
    latencies = []
    boundaries = []
    for i, (event, end) in enumerate(inputs):
        stamp = issued[i]
        require(i == event and stamp < end and end in presentations)
        latencies.append(end - stamp)
        index = bisect_left(commits, stamp)
        if index < steps:
            boundaries.append(commits[index] - stamp)
    times = [end for _, _, end in frames]
    return {
        "solver_updates_s": steps * SIZE * 1e9 / commits[-1],
        "background_updates_s": row["background_steps"] * SIZE * 1e9 / row["elapsed_ns"],
        "presented": len(frames) if view else 0,
        "exported": len(frames) if mode == "export" else 0,
        "fps": len(frames) * 1e9 / row["elapsed_ns"] if view else None,
        "bytes_transferred": len(frames) * SIZE * 4,
        "frame_interval_p95_ms": p95([b - a for a, b in pairwise(times)]),
        "consumer_p95_ms": p95([end - begin for _, begin, end in frames]),
        "unacknowledged": unacked,
        "input_p95_ms": p95(latencies, unacked),
        "next_boundary_p95_ms": p95(boundaries),
    }


def verify(data):
    require(
        data["schema"] == "biosphere.preview.v1"
        and data["field"] == [1024, 1024]
        and data["preview_hz"] == 40
        and data["input_period_ms"] == 47
        and data["slow_delay_ms"] == 100
    )
    rows = data["rows"]
    require([r["mode"] for r in rows] == list(MODES))
    require(len({r["state_sha256"] for r in rows}) == 1)
    for row in rows:
        require(row["summary"] == summarize(row, 32 if data["smoke"] else 1536))
    local = rows[1]["summary"]
    return (
        not data["smoke"]
        and data["cpu"] == "Apple M1 Pro"
        and rows[1]["renderer"] == "metal"
        and rows[1]["device_sampled_peak_bytes"] > 0
        and rows[2]["producer_skips"] > 0
        and len(rows[1]["issued_ns"]) >= 40
        and local["fps"] >= 30
        and local["input_p95_ms"] is not None
        and local["input_p95_ms"] < 100
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    env = os.environ.copy()
    cpu = "smoke"
    if args.smoke:
        env["SDL_VIDEODRIVER"] = "dummy"
    else:
        cpu = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    data = {
        "schema": "biosphere.preview.v1",
        "cpu": cpu,
        "platform": platform.platform(),
        "smoke": args.smoke,
        "binary_sha256": hashlib.sha256(args.binary.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(
            Path(__file__).with_suffix(".cpp").read_bytes()
        ).hexdigest(),
        "field": [1024, 1024],
        "preview_hz": 40,
        "input_period_ms": 47,
        "slow_delay_ms": 100,
        "background": "independent continuous CPU Gray-Scott 1024 x 1024",
        "rows": [],
    }
    for mode in MODES:
        row = json.loads(
            subprocess.check_output(
                [args.binary.resolve(), mode, "smoke" if args.smoke else "display"],
                env=env,
                timeout=120,
            )
        )
        row["summary"] = summarize(row, 32 if args.smoke else 1536)
        data["rows"].append(row)
        print(
            mode,
            row["summary"],
            "skips",
            row["producer_skips"],
            "device",
            row["device_sampled_peak_bytes"],
            flush=True,
        )
    data["met_target"] = verify(data)
    print("met_target", data["met_target"])
    if args.output:
        with args.output.open("x") as stream:
            json.dump(data, stream, separators=(",", ":"))
            stream.write("\n")


if __name__ == "__main__":
    main()
