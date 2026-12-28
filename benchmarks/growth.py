"""SYS27 B04. Time bounded growth and one-generation recovery in fresh processes."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grids import conditions, metadata, spread

ROOT = Path(__file__).resolve().parents[1]
CAPS = (20, 300, 2048)
METRICS = ("preflight_ns", "growth_ns", "recovery_ns")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def invoke(binary, *args, code=0):
    start = time.perf_counter_ns()
    proc = subprocess.run([binary, *map(str, args)], capture_output=True, timeout=120, check=False)
    elapsed = time.perf_counter_ns() - start
    if proc.returncode != code:
        raise RuntimeError(
            f"{args[0]} returned {proc.returncode}, expected {code}: {proc.stderr[-500:]!r}"
        )
    return proc.stdout, elapsed


def state(folder, kind, backend, depth):
    if kind == "recursive":
        report = json.loads((folder / "report.json").read_bytes())
        data = (folder / "state.bin").read_bytes()
        check(report["generation"] == depth and not report["once"]["budget_stop"], "invalid depth")
        check(
            report["once"]["visits"] == report["nodes"]
            and report["once"]["links"] == 3 * 2**depth + 1,
            "traversal mismatch",
        )
        check(hashlib.sha256(data).hexdigest() == report["state_sha256"], "recursive digest")
        return report["nodes"], data, report["stop_reason"], "host CPU"
    report = json.loads((folder / "reports/summary.json").read_bytes())["hypergraph"][0]
    check(report["backend"] == backend and report["end"] == depth, "wrong placement or endpoint")
    out = folder / report["path"] / "output"
    data = (out / f"{depth}.hg").read_bytes()
    ids = json.loads((out / f"{depth}.manifest.json").read_bytes())["birth_ids"]
    check(
        report["live_counts"][-1] == len(ids) == len(set(ids)) and all(len(i) == 32 for i in ids),
        "birth evidence",
    )
    check(hashlib.sha256(data).hexdigest() == report["sha256"][str(depth)], "H2 digest")
    return (
        len(ids),
        data + "".join(ids).encode(),
        report["stop_reason"],
        report["placement"]["device"],
    )


def point(binary, kind, backend, cap):
    recursive = kind == "recursive"
    depth = ((cap - 1) // 2 if recursive else cap).bit_length() - 1
    live = 2 ** (depth + 1) + 1 if recursive else 2**depth
    child_cap = 2 * live - 1 if recursive else 2 * live
    key = "nodes" if recursive else "edges"
    reason = "node_cap" if recursive else "edge_capacity"
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "source.json"
        if recursive:
            plan = json.loads((ROOT / "examples/recursive.json").read_text())
            plan.update(generations=depth + 1, node_cap=cap, frontier_cap=4096)
            larger = {**plan, "node_cap": child_cap}
            preflight = ["recursive-plan", source]
            run = "recursive"
        else:
            recipe = (
                (ROOT / "examples/growth.yaml")
                .read_text()
                .replace("backend: cpu", "backend: " + backend)
                .replace("at: 5", f"at: {depth + 1}")
            )
            plan = recipe.replace("edge_cap: 20", f"edge_cap: {cap}")
            larger = recipe.replace("edge_cap: 20", f"edge_cap: {child_cap}")
            preflight = ["plan", source]
            run = "run"
        source.write_text(json.dumps(plan) if recursive else plan)
        target = root / "larger.json"
        target.write_text(json.dumps(larger) if recursive else larger)
        trials = []
        for i in range(8):
            parent = root / f"parent{i}"
            child = root / f"child{i}"
            output, t1 = invoke(binary, *preflight)
            forecast = json.loads(output)
            if not recursive:
                (forecast,) = forecast["growth_forecast"].values()
            _, t2 = invoke(binary, run, source, parent, code=1)
            saved = state(parent, kind, backend, depth)
            n, data, stop, device = saved
            size = len(data) if recursive else len(data) - 32 * n
            payload = n * (32 if recursive else 48)
            check(
                n == live == forecast[key]
                and reason == stop == forecast["stop_reason"]
                and depth == forecast["generation"]
                and size == forecast["checkpoint_bytes"]
                and payload == forecast["peak_live_bytes"],
                "preflight mismatch",
            )
            recovery = (
                ["recursive", target, child, parent]
                if recursive
                else ["restore", parent, depth, child, "--edge-cap", child_cap]
            )
            _, t3 = invoke(binary, *recovery)
            result = state(child, kind, backend, depth + 1)
            check(
                result[0] == child_cap and result[2] == "horizon" and result[3] == device,
                "child boundary",
            )
            check(state(parent, kind, backend, depth) == saved, "parent changed")
            trials.append(
                {
                    "preflight_ns": t1,
                    "growth_ns": t2,
                    "recovery_ns": t3,
                    "live": n,
                    "checkpoint_bytes": size,
                    "peak_live_bytes": payload,
                    "parent_sha256": hashlib.sha256(data).hexdigest(),
                    "child_sha256": hashlib.sha256(result[1]).hexdigest(),
                }
            )
        fresh = root / "fresh"
        invoke(binary, run, target, fresh)
        reference = state(fresh, kind, backend, depth + 1)
        check(reference == result, "uninterrupted mismatch")
        digest = hashlib.sha256(reference[1]).hexdigest()
        check(
            all(
                t["child_sha256"] == digest and t["parent_sha256"] == trials[0]["parent_sha256"]
                for t in trials
            ),
            "nonrepeatable state",
        )
        return {
            "kind": kind,
            "backend": backend,
            "cap": cap,
            "child_cap": child_cap,
            "device": device,
            "forecast": forecast,
            "cold": trials[0],
            "warmup": trials[1],
            "trials": trials[2:],
            "uninterrupted_sha256": digest,
            "summary": {k: spread([t[k] for t in trials[2:]]) for k in METRICS},
        }


def regressions(report, baseline):
    check(
        baseline["status"] == "complete"
        and report["cpu"] not in ("unknown", "")
        and all(report[k] == baseline[k] for k in ("schema", "cpu", "machine", "accelerator")),
        "incompatible baseline",
    )
    losses = []
    for new, old in zip(report["points"], baseline["points"], strict=True):
        check(
            all(
                new[k] == old[k]
                for k in ("device", "kind", "backend", "cap", "child_cap", "uninterrupted_sha256")
            )
            and len(old["trials"]) == 6,
            "incompatible point",
        )
        for k in METRICS:
            previous = spread([t[k] for t in old["trials"]])["median"]
            ratio = new["summary"][k]["median"] / previous
            if ratio > 1.1:
                losses.append(
                    {
                        "kind": new["kind"],
                        "backend": new["backend"],
                        "cap": new["cap"],
                        "metric": k,
                        "increase_pct": 100 * (ratio - 1),
                    }
                )
    return losses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    folder = args.directory.resolve()
    report = metadata(folder, args.accelerator, "biosphere.growth.v1")
    report["clock"] = "process perf_counter_ns"
    backends = ["cpu"] + ([args.accelerator] if args.accelerator else [])
    binaries = ["biosphere", "biosphere-hypergraph"] + [
        "biosphere-hypergraph-" + b for b in backends[1:]
    ]
    report["binaries"] = {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in binaries
    }
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for kind in ("doubling", "recursive"):
                for cap in CAPS:
                    for backend in backends if kind == "doubling" else ["cpu"]:
                        print(kind, cap, backend, flush=True)
                        result = point(folder / "biosphere", kind, backend, cap)
                        if backend != "cpu":
                            prior = report["points"][-1]
                            check(
                                prior["uninterrupted_sha256"] == result["uninterrupted_sha256"]
                                and prior["cold"]["parent_sha256"]
                                == result["cold"]["parent_sha256"],
                                "cross-device mismatch",
                            )
                        report["points"].append(result)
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
        raise SystemExit("median latency increased over 10%, investigate before release")


if __name__ == "__main__":
    main()
