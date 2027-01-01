"""SYS27 B01–B03. Run sequentially on an otherwise idle Release build."""

import argparse
import hashlib
import json
import platform
import re
import subprocess
import time
from pathlib import Path
from statistics import median

REWRITES = {"regular": (10000, 100000, 1000000), "skewed": (10000, 100000, 1000000)}
POINTS = {"life": (127, 1024, 4096), "field": (512, 2048, 4096)}


def spread(values):
    return {"median": median(values), "minimum": min(values), "maximum": max(values)}


def rewrite_summary(point):
    n = point["edges"]
    shape = point["shape"]
    if n not in REWRITES[shape] or len(point["trials"]) != 6:
        raise ValueError("invalid B03 workload")
    pairs, wins = (n, n // 2) if shape == "regular" else (99 * n // 100, 19 * n // 100)
    cpu = point["backend"] == "cpu"
    threads = point.get("cpu_threads")
    if threads is not None and (not cpu or type(threads) is not int or not 1 <= threads <= 32):
        raise ValueError("invalid B03 CPU team")
    # CPU holds the result and a claimed byte per edge. Accelerators
    # hold two packed buffers as well as the returned edges and decisions.
    payload = 12 * pairs + 17 * n if cpu else 96 * n + 52 * pairs + 8
    for row in [point["cold"], point["warmup"], *point["trials"]]:
        if (
            row.get("cpu_threads") != threads
            or (threads is not None and type(row.get("cpu_threads")) is not int)
            or row["elapsed_ns"] <= 0
            or row["device"] != point["cold"]["device"]
            or row["candidates"] != pairs
            or row["committed"] != wins
            or row["peak_payload_bytes"] != payload
            or row["rounds"] != (0 if cpu else 2)
            or row["dispatches"] != (1 if cpu else 6)
        ):
            raise ValueError("invalid B03 trial")
    return {
        "candidates_s": spread([pairs * 1e9 / r["elapsed_ns"] for r in point["trials"]]),
        "committed_s": spread([wins * 1e9 / r["elapsed_ns"] for r in point["trials"]]),
        "conflict_fraction": (pairs - wins) / pairs,
        "peak_bytes_per_edge": payload / n,
        # The 4-byte sort index is released before resolving the batch.
        "scratch_bytes_per_edge": max(4, (payload - 16 * n - 12 * pairs) / n),
    }


def summarize(point):
    if point["id"] == "B03":
        return rewrite_summary(point)
    sites = point["width"] * point["height"]
    updates = sites * point["steps"]
    raw = point["trials"]
    life = point["id"] == "B01"
    if len(point["warmup"]) != (2 if life else 1) or len(raw) != (12 if life else 6):
        raise ValueError("incomplete workload")
    for i, row in enumerate([point["cold"], *point["warmup"], *raw]):
        if row["elapsed_ns"] <= 0 or row["device"] != point["cold"]["device"]:
            raise ValueError("invalid trial")
        if life:
            dispatch = row["dispatch_ns"]
            if (
                len(dispatch) != (1 if i == 0 else point["steps"])
                or min(dispatch) < 0
                or sum(dispatch) > row["elapsed_ns"]
            ):
                raise ValueError("invalid dispatch timings")
        elif not (0 <= row["max_fraction"] <= 1 and 0 <= row["rms"] <= row["max_abs"]):
            raise ValueError("invalid field error")
    if life:
        for i, row in enumerate(raw):
            if row["preview_bytes"] != updates * ((i + i // 2) % 2):
                raise ValueError("invalid preview order or volume")
    headless = [r for r in raw if not r.get("preview_bytes")]
    if [r["pair"] for r in headless] != list(range(6)):
        raise ValueError("incomplete repetitions")
    rates = [updates * 1e9 / r["elapsed_ns"] for r in headless]
    result = {"updates_s": spread(rates)}
    if point["id"] == "B01":
        preview = [r for r in raw if r["preview_bytes"]]
        if [r["pair"] for r in preview] != list(range(6)):
            raise ValueError("incomplete preview pairs")
        result.update(
            dispatch_ns=spread([t for r in headless for t in r["dispatch_ns"]]),
            preview_overhead_pct=spread(
                [100 * (b["elapsed_ns"] / a["elapsed_ns"] - 1) for a, b in zip(headless, preview)]
            ),
            preview_updates_s=spread([updates * 1e9 / r["elapsed_ns"] for r in preview]),
        )
    else:
        result.update(
            effective_GB_s=spread([v * 16 / 1e9 for v in rates]),
            peak_backend_bytes=point["grid_buffer_bytes"] + point["staging_bytes"],
            max_abs=max(r["max_abs"] for r in raw),
            max_fraction=max(r["max_fraction"] for r in raw),
        )
    return result


def dimensions(point):
    keys = ("shape", "edges") if point["id"] == "B03" else ("width",)
    return {key: point[key] for key in keys}


def comparison(points):
    rates = {}
    rows = []
    for p in points:
        key = p["id"], *dimensions(p).values()
        rate = p["summary"]["committed_s" if p["id"] == "B03" else "updates_s"]["median"]
        if p["backend"] == "cpu":
            rates[key] = rate
        else:
            rows.append(
                {
                    "id": p["id"],
                    **dimensions(p),
                    "backend": p["backend"],
                    "speedup_vs_cpu": rate / rates[key],
                }
            )
    return rows


def regressions(report, baseline):
    if baseline["status"] != "complete":
        raise ValueError("incomplete benchmark baseline")
    for key in ("schema", "cpu", "machine", "accelerator"):
        if report[key] != baseline[key] or report[key] in ("", "unknown"):
            raise ValueError("incompatible benchmark baseline")
    rows = []
    for new, old in zip(report["points"], baseline["points"], strict=True):
        if (
            any(
                new.get(k) != old.get(k)
                for k in (
                    "id",
                    "backend",
                    "width",
                    "height",
                    "steps",
                    "precision",
                    "cpu_threads",
                    "shape",
                    "edges",
                )
            )
            or new["cold"]["device"] != old["cold"]["device"]
        ):
            raise ValueError("incompatible workload or device")
        previous = summarize(old)
        for metric in ("updates_s", "preview_updates_s", "committed_s"):
            if metric in new["summary"]:
                ratio = new["summary"][metric]["median"] / previous[metric]["median"]
                if ratio < 0.9:
                    rows.append(
                        {
                            "id": new["id"],
                            **dimensions(new),
                            "backend": new["backend"],
                            "metric": metric,
                            "loss_pct": 100 * (1 - ratio),
                        }
                    )
    return rows


def read(*cmd):
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def conditions():
    if platform.system() == "Darwin":
        return {
            "power": read("pmset", "-g", "batt").splitlines()[0],
            "thermal": read("pmset", "-g", "therm"),
        }
    return {"power": "unknown", "thermal": "unknown"}


def run_point(directory, engine, width, backend, cpu_threads=None):
    shape = engine if engine in REWRITES else None
    if shape:
        engine = "hypergraph"
    suffix = "" if backend == "cpu" else "-" + backend
    binary = directory / (
        "biosphere-" + engine + suffix + (".exe" if platform.system() == "Windows" else "")
    )
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    start = time.perf_counter_ns()
    cmd = [binary, "--benchmark", backend, str(width)]
    if shape:
        cmd.append(shape)
    if cpu_threads is not None:
        if not shape or backend != "cpu":
            raise ValueError("CPU threads require B03 CPU execution")
        cmd.append(str(cpu_threads))
    output = subprocess.check_output(cmd, text=True)
    wall = time.perf_counter_ns() - start
    p = json.loads(output)
    if p.get("cpu_threads") != cpu_threads:
        raise ValueError("B03 CPU thread count mismatch")
    if shape:
        if (p["backend"], p["id"], p["edges"], p["shape"]) != (backend, "B03", width, shape):
            raise ValueError("unexpected B03 result")
    elif (p["backend"], p["id"], p["width"], p["height"], p["steps"]) != (
        backend,
        "B01" if engine == "life" else "B02",
        width,
        131 if width == 127 else width,
        8,
    ):
        raise ValueError("unexpected worker result")
    p.update(process_ns=wall, worker_sha256=digest, summary=summarize(p))
    return p


def metadata(directory, accelerator, schema):
    info = json.loads((directory / "build-info.json").read_text())
    if info["build_type"] != "Release" or (accelerator and info["probe"] != accelerator):
        raise ValueError("need matching Release build")
    flags = {}
    for block in (directory / "build.ninja").read_text().split("\n\n"):
        if (
            block.startswith(("build CMakeFiles/biosphere", "build CMakeFiles/batch-life.dir/"))
            and "trace.dir" not in block
            and re.search(
                r"/(compute/(cpu|metal)/|apps/cli/)?(life|field|hypergraph|arena|main|batch_life|campaign|process|publication|transport|system|machine|sparse|uneven)(_worker|_gpu)?\.(cpp|mm|cu|hip)\.o:",
                block.splitlines()[0],
            )
        ):
            flags[block.split(":")[0].removeprefix("build CMakeFiles/")] = re.search(
                r"  FLAGS = (.+)", block
            )[1]
    if not flags:
        raise ValueError("missing compiler flags")
    cpu = platform.processor() or "unknown"
    if platform.system() == "Darwin":
        cpu = read("sysctl", "-n", "machdep.cpu.brand_string")
    elif platform.system() == "Linux":
        cpu = next(
            (
                line.split(":")[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            cpu,
        )
    return {
        "schema": schema,
        "cpu": cpu,
        "machine": platform.machine(),
        "os": platform.platform(),
        "build": info,
        "flags": flags,
        "accelerator": accelerator,
        "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "before": conditions(),
        "clock": "steady_clock ns, process perf_counter_ns",
        "frequency_hz": None,
        "points": [],
        "status": "incomplete",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    parser.add_argument("--rewrites", action="store_true", help="run B03 ordered rewrites")
    parser.add_argument("--cpu-threads", type=int, help="B03 CPU threads, 1 to 32")
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.cpu_threads is not None and (not args.rewrites or not 1 <= args.cpu_threads <= 32):
        parser.error("--cpu-threads requires --rewrites and a count from 1 to 32")
    directory = args.directory.resolve()
    schema = "biosphere.rewrites.v1" if args.rewrites else "biosphere.grids.v1"
    report = metadata(directory, args.accelerator, schema)
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for engine, widths in (REWRITES if args.rewrites else POINTS).items():
                for width in widths:
                    for backend in ["cpu", args.accelerator] if args.accelerator else ["cpu"]:
                        print(engine, width, backend, flush=True)
                        threads = args.cpu_threads if backend == "cpu" else None
                        report["points"].append(run_point(directory, engine, width, backend, threads))
            report["comparison"] = comparison(report["points"])
            report["investigate"] = None
            if args.baseline:
                data = args.baseline.read_bytes()
                report["baseline_sha256"] = hashlib.sha256(data).hexdigest()
                report["investigate"] = regressions(report, json.loads(data))
            report["status"] = "complete"
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")
    if report["investigate"]:
        raise SystemExit("throughput regression exceeds 10%, investigate before release")


if __name__ == "__main__":
    main()
