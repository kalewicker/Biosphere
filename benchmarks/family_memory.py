"""Measure a fresh CLI process tree for each frozen SUB16 family."""

import argparse
import ctypes
import json
import platform
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryFile

from families import programs, sha, summarize

FAMILIES = [f"SUB{i:02}" for i in range(1, 13)]
LIMIT = 256 * 1024**2
REPETITIONS = 2
INTERVAL_MS = 0.25
SCHEMA = "biosphere.family-rss.v1"
if platform.system() == "Darwin":
    list_children = ctypes.CDLL(None).proc_listchildpids
    list_children.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]


def reference(path, backend):
    raw = path.read_bytes()
    receipt = json.loads(raw)
    schema = "biosphere.family-cpu.v2" if backend == "cpu" else "biosphere.family-device.v1"
    cases = receipt["cases"]
    if (
        receipt["schema"] != schema
        or receipt["repetitions"] != REPETITIONS
        or [r["id"] for r in cases] != FAMILIES
        or any(r["backend"] != backend for r in cases)
    ):
        raise ValueError("wrong family reference")
    return sha(raw), cases


def validate_sample(row):
    if any(
        type(row[key]) is not int or row[key] <= 0
        for key in (
            "elapsed_ns",
            "samples",
            "largest_gap_ns",
            "max_processes",
            "tree_peak_bytes",
            "root_peak_bytes",
            "descendants_peak_bytes",
        )
    ):
        raise ValueError("invalid memory observation")
    peak = row["tree_peak_bytes"]
    root = row["root_peak_bytes"]
    children = row["descendants_peak_bytes"]
    if (
        row["samples"] < 2
        or row["max_processes"] < 2
        or row["largest_gap_ns"] > row["elapsed_ns"]
        or not max(root, children) <= peak <= root + children
    ):
        raise ValueError("inconsistent process tree")
    if peak > LIMIT:
        raise ValueError("sampled process tree exceeds 256 MiB")


def descendants_of(root):
    """Avoid a full system process scan for each sub-millisecond sample."""
    import psutil

    if not psutil.MACOS:
        yield from root.children(recursive=True)
        return

    pending = [root.pid]
    seen = set(pending)
    buffer = (ctypes.c_int * 128)()
    while pending:
        count = list_children(pending.pop(), buffer, ctypes.sizeof(buffer))
        if count < 0 or count >= len(buffer):
            raise RuntimeError("child enumeration failed or truncated")
        for pid in buffer[:count]:
            if pid in seen:
                continue
            seen.add(pid)
            try:
                proc = psutil.Process(pid)
            except psutil.NoSuchProcess:
                continue
            pending.append(pid)
            yield proc


def measure(cli, backend, case):
    import psutil

    command = [cli, "project", "families", "--run", case["id"], "--backend", backend]
    tree = root_peak = child_peak = samples = processes = gap = 0
    start = last = time.monotonic_ns()
    # Redirect both pipes to files so a full pipe cannot stall the sampled process.
    with (
        TemporaryFile() as out,
        TemporaryFile() as err,
        subprocess.Popen(command, stdout=out, stderr=err) as child,
    ):
        try:
            root = psutil.Process(child.pid)
            while child.poll() is None:
                now = time.monotonic_ns()
                if now - start > 90_000_000_000:
                    raise TimeoutError(case["id"])
                try:
                    descendants = list(descendants_of(root))
                    resident = root.memory_info().rss
                except psutil.NoSuchProcess:
                    continue
                children = count = 0
                for proc in descendants:
                    try:
                        children += proc.memory_info().rss
                        count += 1
                    except psutil.NoSuchProcess:
                        continue
                processes = max(processes, 1 + count)
                root_peak = max(root_peak, resident)
                child_peak = max(child_peak, children)
                tree = max(tree, resident + children)
                samples += 1
                gap = max(gap, now - last)
                last = now
                time.sleep(INTERVAL_MS / 1000)
        finally:
            if child.poll() is None:
                child.kill()
        end = time.monotonic_ns()
        if child.returncode:
            err.seek(0)
            raise subprocess.CalledProcessError(child.returncode, command, stderr=err.read())
        out.seek(0)
        if summarize(json.load(out), backend) != [case]:
            raise ValueError(f"{case['id']} differs from reference")
    return {
        "elapsed_ns": end - start,
        "samples": samples,
        "largest_gap_ns": max(gap, end - last),
        "max_processes": processes,
        "tree_peak_bytes": tree,
        "root_peak_bytes": root_peak,
        "descendants_peak_bytes": child_peak,
    }


def verify(report, reference_digest, backend):
    if (
        report["schema"] != SCHEMA
        or report["backend"] != backend
        or report["reference_sha256"] != reference_digest
        or report["limit_bytes"] != LIMIT
        or report["sleep_ms"] != INTERVAL_MS
        or report["status"] != "passed"
        or list(report["cases"]) != FAMILIES
    ):
        raise ValueError("incomplete memory receipt")
    for rows in report["cases"].values():
        if len(rows) != REPETITIONS:
            raise ValueError("missing repetition")
        for row in rows:
            validate_sample(row)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("backend", choices=("cpu", "metal", "cuda", "rocm"))
    p.add_argument("reference", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    import psutil

    directory = args.directory.resolve()
    digest, cases = reference(args.reference, args.backend)
    report = {
        "schema": SCHEMA,
        "backend": args.backend,
        "reference_sha256": digest,
        "programs_sha256": programs(directory, args.backend),
        "host": platform.platform(),
        "build": json.loads((directory / "build-info.json").read_bytes()),
        "psutil": psutil.__version__,
        "limit_bytes": LIMIT,
        "sleep_ms": INTERVAL_MS,
        "status": "failed",
        "cases": {},
    }
    with args.output.open("x") as stream:
        try:
            for _ in range(REPETITIONS):
                for case in cases:
                    rows = report["cases"].setdefault(case["id"], [])
                    row = measure(directory / "biosphere", args.backend, case)
                    rows.append(row)
                    validate_sample(row)
            report["status"] = "passed"
            verify(report, digest, args.backend)
        except BaseException as exc:
            report["status"] = "failed"
            report["error"] = type(exc).__name__
            raise
        finally:
            stream.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
