"""Reconcile E13-v2 samples and recovery checks. Duration alone cannot qualify a release."""

import argparse
import hashlib
import json
import re
from pathlib import Path

NS = 1_000_000_000
HISTORY = "c1fe60a17be202c06f3144dab6708102c17452808a341c4e91d07637290b4a85"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, minimum=0):
    require(type(value) is int and value >= minimum, "invalid counter")
    return value


def check_clock(row, previous, maximum):
    now = integer(row["elapsed_ns"])
    wall = integer(row["wall_ns"], 1)
    if previous:
        require(wall > previous["wall_ns"], "wall clock reversed")
        delta = now - previous["elapsed_ns"]
        require(0 < delta <= maximum, "sampling gap or reversed clock")
        require(
            abs(wall - previous["wall_ns"] - delta) <= 2 * NS, "wall and monotonic clocks diverged"
        )
    return now


def verify(report, journal, target="smoke"):
    backend = report["backend"]
    require(
        report["protocol"] == "E13-v2"
        and report["status"] == "passed"
        and report["stage"] == "complete"
        and report["release_qualified"] is False
        and backend in ("cpu", "metal", "cuda", "rocm"),
        "incomplete E13 receipt",
    )
    require(
        report["restored_frames"] == 20
        and report["file_limit_bytes"] == 128
        and report["reconciled_attempts"] == 4
        and report["history_sha256"] == HISTORY,
        "missing recovery checks",
    )
    for k in (
        "worker_sha256",
        "archive_sha256",
        "payload_sha256",
        "journal_sha256",
        "mixed_frames_sha256",
    ):
        require(re.fullmatch("[0-9a-f]{64}", report[k]), "invalid digest")
    life = report["endurance"]
    mixed = report["mixed"]
    backends = ["cpu"] if backend == "cpu" else ["cpu", backend]
    duration = integer(report["requested_seconds"], 1)
    mixed_duration = integer(mixed["requested_seconds"])
    require(
        duration <= 86400 and mixed_duration <= 259200 and mixed["backends"] == backends,
        "invalid workload",
    )
    require(
        life["backend"] == backend
        and isinstance(life["device"], str)
        and life["device"].strip()
        and life["kernel"] == ("cpu_life" if backend == "cpu" else "life_step")
        and life["warmup_steps"] == 256
        and life["buffer_bytes"] == (8192 if backend == "cpu" else 8196),
        "wrong endurance placement",
    )
    n = integer(life["rss_samples"], 2)
    cycles = integer(mixed["cycles"], 1)
    require(mixed["campaigns"] == cycles * 3 * len(backends), "incomplete mixed cycles")
    sha = hashlib.sha256()
    peak = 0
    previous = None
    with journal.open("rb") as stream:

        def take(phase):
            line = stream.readline(2048)
            require(line.endswith(b"\n"), "missing or truncated sample")
            sha.update(line)
            row = json.loads(line)
            require(row["phase"] == phase, "incorrect phase")
            return row

        for i in range(n):
            row = take("life")
            elapsed = check_clock(row, previous, 2 * NS)
            steps = integer(row["steps"])
            rss = integer(row["rss_bytes"], 1)
            if not i:
                require(elapsed == steps == 0 and rss == life["baseline_bytes"], "invalid baseline")
            else:
                require(steps % 64 == 0 and steps > previous["steps"], "invalid block count")
                require(
                    previous["elapsed_ns"] < duration * NS
                    and (i == n - 1 or elapsed - previous["elapsed_ns"] >= NS),
                    "invalid sample interval",
                )
            peak = max(peak, rss)
            previous = row
        require(
            elapsed >= duration * NS
            and abs(life["seconds"] - elapsed / NS) < 1e-9
            and life["measured_steps"] == steps
            and life["final_bytes"] == rss
            and life["peak_sample_bytes"] == peak
            and peak <= life["baseline_bytes"] + 32 * 1024**2,
            "endurance totals or memory mismatch",
        )
        last_life = previous
        previous = take("mixed")
        require(previous["wall_ns"] >= last_life["wall_ns"], "mixed phase precedes endurance")
        require(check_clock(previous, None, 0) == previous["cycle"] == 0, "missing mixed start")
        for cycle in range(1, cycles + 1):
            row = take("mixed")
            elapsed = check_clock(row, previous, 60 * NS * 6 * len(backends))
            require(
                row["cycle"] == cycle
                and row["frames_sha256"] == report["mixed_frames_sha256"]
                and (cycle == 1 or previous["elapsed_ns"] < mixed_duration * NS),
                "mixed replay or cycle mismatch",
            )
            previous = row
        require(
            not stream.read(1) and sha.hexdigest() == report["journal_sha256"],
            "journal digest or length mismatch",
        )
        require(
            elapsed >= mixed_duration * NS and mixed["seconds"] == elapsed / NS,
            "mixed duration mismatch",
        )
    if target != "smoke":
        require(
            backend != "cpu"
            and life["device"] != "host CPU"
            and report["build"]["build_type"] == "Release"
            and report["build"]["probe"] == backend,
            "requires a Release GPU build",
        )
        require(
            (target == "day" and duration == 86400)
            or (target == "mixed" and mixed_duration == 259200),
            "requested endurance window not covered",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--require", choices=["smoke", "day", "mixed"], default="smoke")
    args = parser.parse_args()
    try:
        verify(
            json.loads(args.receipt.read_bytes()), args.receipt.with_suffix(".jsonl"), args.require
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(f"E13 {args.require} evidence reconciled. Release qualification remains open.")
