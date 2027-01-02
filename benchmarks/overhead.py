"""Compare serial headless campaigns with minimal loops on the same build."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from grids import conditions, metadata, spread

LONG = "biosphere.long-life-overhead.v1"
LONG_FIELD = "biosphere.long-field-overhead.v1"
FIELD_TIMING = "biosphere.field-timing.v1"
PHASES = {
    "advance_ns",
    "validate_ns",
    "pressure_ns",
    "persist_ns",
    "observe_ns",
    "worker_other_ns",
    "outside_worker_ns",
}
PROFILES = {
    FIELD_TIMING: (["field"], 4096),
    "biosphere.overhead.v1": (["life", "field"], 256),
    LONG: (["life"], 4096),
    LONG_FIELD: (["field"], 4096),
}
WIDTH = {"life": 496, "field": 352}
TREATMENTS = {"life": ["torus", "wall"], "field": ["periodic"]}


def recipe(directory, engine, backend, smoke, extended=False):
    example = "life.yaml" if engine == "life" else "gray-scott.yaml"
    doc = json.loads(
        subprocess.check_output([directory / "biosphere", "plan", ROOT / "examples" / example])
    )["recipe"]
    width = 16 if smoke else WIDTH[engine]
    steps = 8 if smoke else (4096 if extended else 256)
    doc["model"]["parameters"].update(width=width, height=width)
    doc["execution"]["backend"] = backend
    doc["execution"]["stop"]["at"] = steps
    doc["record"]["checkpoint_every"] = steps
    if engine == "life":
        doc["record"]["observations"][1]["every"] = steps
        doc["analysis"]["endpoints"][0]["at"] = steps
    else:
        if extended:
            doc["study"]["question"] = "How does a central perturbation diffuse over 4096 steps?"
        doc["model"]["initial"]["cells"][0].update(x=width // 2, y=width // 2)
        doc["record"]["snapshot_every"] = steps
    return doc


def pair(directory, engine, backend, doc, reverse, smoke=False, timing=False):
    steps = doc["execution"]["stop"]["at"]
    suffix = "" if backend == "cpu" else "-" + backend
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "campaign"
        study = Path(tmp) / "study.yaml"
        study.write_text(json.dumps(doc))
        commands = {
            "minimal": [directory / ("minimal-" + engine + suffix)]
            + (["--smoke"] if smoke else ["--long"] if steps == 4096 else []),
            "campaign": [directory / "biosphere", "run", study, root],
        }
        result = {"order": list(commands)[::-1] if reverse else list(commands)}
        env = os.environ.copy()
        env.pop("BIOSPHERE_FIELD_TIMING", None)
        if timing:
            env["BIOSPHERE_FIELD_TIMING"] = "1"
        for key in result["order"]:
            start = time.perf_counter_ns()
            raw = subprocess.check_output(commands[key], timeout=180, env=env)
            result[key + "_ns"] = time.perf_counter_ns() - start
            if key == "minimal":
                result["loops"] = json.loads(raw)
        summary = json.loads((root / "reports/summary.json").read_bytes())
        traces = {t["run_id"]: t for t in summary[engine]}
        if (
            len(traces) != len(TREATMENTS[engine])
            or len(summary[engine]) != len(traces)
            or len(summary["runs"]) != len(traces)
            or {run["run_id"] for run in summary["runs"]} != set(traces)
        ):
            raise ValueError("campaign run set mismatch")
        actual = {}
        for run in summary["runs"]:
            t = traces[run["run_id"]]
            if timing:
                attempt = root / run["source"]
                lines = (attempt / "logs/stderr.log").read_text().splitlines()
                (line,) = [line for line in lines if line.startswith("field-timing ")]
                phases = json.loads(line.removeprefix("field-timing "))
                meter = json.loads((attempt / "output/writer.json").read_bytes())["meter"]
                if meter["steps"] != steps or phases["observe_ns"] != meter["observer_ns"]:
                    raise ValueError("worker timing mismatch")
                phases["worker_other_ns"] = meter["host_elapsed_ns"] - sum(phases.values())
                phases["outside_worker_ns"] = result["campaign_ns"] - meter["host_elapsed_ns"]
                result["phases"] = phases
            snapshot = root / run["source"] / "output" / f"{steps}.{engine}"
            digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
            if digest != t["sha256"][str(steps)] or t["dispatches"] != steps:
                raise ValueError("campaign snapshot or dispatch mismatch")
            actual[run["treatment"]] = {
                "device": t["placement"]["device"],
                "backend": t["backend"],
                "sha256": digest,
            }
        result["outputs"] = actual
        validate(result, engine, backend, steps)
        return result


def validate(row, engine, backend, steps):
    if [r["treatment"] for r in row["loops"]] != TREATMENTS[engine] or set(row["outputs"]) != set(
        TREATMENTS[engine]
    ):
        raise ValueError("incomplete treatment set")
    for run in row["loops"]:
        if (
            run["steps"] != steps
            or run["backend"] != backend
            or not run["device"]
            or not re.fullmatch("[0-9a-f]{64}", run["sha256"])
            or row["outputs"][run["treatment"]]
            != {k: run[k] for k in ("device", "backend", "sha256")}
        ):
            raise ValueError("unmatched work or endpoint")
    times = [row["campaign_ns"], row["minimal_ns"], *[r["kernel_ns"] for r in row["loops"]]]
    if any(type(x) != int or x <= 0 for x in times) or sum(times[2:]) > times[1]:
        raise ValueError("invalid timing")
    return sum(times[2:])


def validate_phases(row, timing):
    if not timing:
        if "phases" in row:
            raise ValueError("unexpected timing instrumentation")
        return
    phases = row.get("phases", {})
    if (
        set(phases) != PHASES
        or any(type(x) != int or x < 0 for x in phases.values())
        or sum(phases.values()) != row["campaign_ns"]
        or not phases["advance_ns"]
        or not phases["validate_ns"]
    ):
        raise ValueError("invalid field timing breakdown")


def summarize(point, steps=256, timing=False):
    engine = point["engine"]
    if len(point["trials"]) != 6 or point["width"] != WIDTH[engine] or point["steps"] != steps:
        raise ValueError("incomplete workload")
    walls, loops = [], []
    orders = (["minimal", "campaign"], ["campaign", "minimal"])
    for i, row in enumerate([point["cold"], point["warmup"], *point["trials"]]):
        kernel = validate(row, engine, point["backend"], steps)
        if row["outputs"] != point["cold"]["outputs"] or row["order"] != orders[i % 2]:
            raise ValueError("device, result or pair order changed")
        validate_phases(row, timing)
        if i >= 2:
            walls.append(100 * (row["campaign_ns"] / row["minimal_ns"] - 1))
            loops.append(100 * (row["campaign_ns"] / kernel - 1))
    if timing:
        return {
            "phase_ms": {
                k: spread([row["phases"][k] / 1e6 for row in point["trials"]])
                for k in sorted(PHASES)
            },
            "campaign_ms": spread([row["campaign_ns"] / 1e6 for row in point["trials"]]),
        }
    return {
        "overhead_pct": spread(walls),
        "vs_loop_pct": spread(loops),
        "below_5_pct": spread(walls)["median"] < 5,
    }


def verify(report):
    accelerator = report["accelerator"]
    if report["schema"] not in PROFILES:
        raise ValueError("unknown overhead profile")
    engines, steps = PROFILES[report["schema"]]
    expected = [(engine, b) for engine in engines for b in filter(None, ["cpu", accelerator])]
    if (
        report["status"] != "complete"
        or report["build"]["build_type"] != "Release"
        or (accelerator and accelerator != report["build"]["probe"])
        or [(p["engine"], p["backend"]) for p in report["points"]] != expected
    ):
        raise ValueError("invalid overhead matrix")
    life = None
    for point in report["points"]:
        doc = point["recipe"]
        params = doc["model"]["parameters"]
        if (
            doc["execution"]["backend"] != point["backend"]
            or doc["execution"]["stop"]["at"] != steps
            or doc["record"]["checkpoint_every"] != steps
            or params["width"] != point["width"]
            or params["height"] != point["width"]
            or point["summary"] != summarize(point, steps, report["schema"] == FIELD_TIMING)
        ):
            raise ValueError("workload or summary mismatch")
        if point["engine"] == "life":
            hashes = {k: v["sha256"] for k, v in point["cold"]["outputs"].items()}
            if life is not None and hashes != life:
                raise ValueError("Life endpoints differ across devices")
            life = hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="verify an existing receipt in place of a build directory",
    )
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument(
        "--long-life",
        dest="profile",
        action="store_const",
        const=LONG,
        help="run 4096 ticks per Life treatment",
    )
    profile.add_argument(
        "--long-field",
        dest="profile",
        action="store_const",
        const=LONG_FIELD,
        help="run 4096 Gray–Scott steps",
    )
    profile.add_argument(
        "--field-timing",
        dest="profile",
        action="store_const",
        const=FIELD_TIMING,
        help="profile 4096 field steps with worker timers enabled",
    )
    args = parser.parse_args()
    if args.verify:
        if args.output or args.accelerator or args.profile:
            parser.error("verification takes a single receipt")
        report = json.loads(args.directory.read_bytes())
        verify(report)
        for point in report["points"]:
            print(point["engine"], point["backend"], point["summary"])
        return
    if not args.output:
        parser.error("output path required")
    directory = args.directory.resolve()
    schema = args.profile or "biosphere.overhead.v1"
    report = metadata(directory, args.accelerator, schema)
    engines, steps = PROFILES[schema]
    start = time.perf_counter_ns()
    with args.output.open("x") as out:
        try:
            for engine in engines:
                for backend in filter(None, ["cpu", args.accelerator]):
                    doc = recipe(directory, engine, backend, False, steps == 4096)
                    point = {
                        "engine": engine,
                        "backend": backend,
                        "width": WIDTH[engine],
                        "steps": steps,
                        "trials": [],
                        "recipe": doc,
                    }
                    report["points"].append(point)
                    for i in range(8):
                        row = pair(
                            directory, engine, backend, doc, i % 2, timing=schema == FIELD_TIMING
                        )
                        if i < 2:
                            point[["cold", "warmup"][i]] = row
                        else:
                            point["trials"].append(row)
                    point["summary"] = summarize(point, steps, schema == FIELD_TIMING)
                    print(engine, backend, point["summary"], flush=True)
            report["status"] = "complete"
            verify(report)
        except BaseException:
            report["status"] = "incomplete"
            raise
        finally:
            report.update(wall_ns=time.perf_counter_ns() - start, after=conditions())
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
