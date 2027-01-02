"""One connected P01 development case. Measure entire fresh CLI processes."""

import hashlib
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

MODES = ("cpu", "single", "shared", "private")


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(result, reference):
    if result["arrivals"] != reference["arrivals"] or result["dropped"]:
        raise ValueError("delivery mismatch")
    (event,) = result["emissions"]
    if (
        event["cell"] != 0
        or event["emission_us"] != 27750
        or abs(event["crossing_us"] - 27725.8872224) > 5
    ):
        raise ValueError("crossing mismatch")
    error = 0
    for x, y in zip(reference["frames"], result["frames"], strict=True):
        if x["time_us"] != y["time_us"]:
            raise ValueError("clock mismatch")
        for a, b in zip(x["voltage_mV"], y["voltage_mV"], strict=True):
            if not abs(a - b) <= 0.005:
                raise ValueError("voltage mismatch")
            error = max(error, abs(a - b))
    return error


def measure(prefix):
    cli = prefix / "bin/biosphere"
    worker = cli.parent / "biosphere-point-metal"
    fixture = prefix / "share/biosphere/examples/neuro-lif.json"
    doc = json.loads(fixture.read_bytes())
    if doc["population"]["count"] != 257 or doc["until_us"] != 40000:
        raise ValueError("expected original P01 point fixture")
    report = {
        "fixture_sha256": checksum(fixture),
        "executable_sha256": {p.name: checksum(p) for p in (cli, worker)},
        "probe": json.loads(subprocess.check_output([worker, "--probe"], timeout=30)),
        "ticks_per_batch": 64,
        "measure": "fresh CLI launch through stdout capture and process exit, warm-up excluded",
        "samples": [],
    }
    reference = None
    digests = {}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "study.json"
        for trial in range(9):
            offset = max(0, trial - 1) % 4
            for mode in MODES[offset:] + MODES[:offset]:
                config = doc.copy()
                args = [cli, "substrate", path]
                if mode != "cpu":
                    args.extend(["--backend", "metal"])
                    config["precision"] = "fp32"
                    if mode != "single":
                        config["metal_batch"] = {"storage": mode, "ticks": 64}
                path.write_text(json.dumps(config))
                start = time.perf_counter_ns()
                raw = subprocess.check_output(args, timeout=45)
                wall = time.perf_counter_ns() - start
                result = json.loads(raw)
                place = result.pop("placement")
                if mode == "cpu":
                    if place["backend"] != "cpu":
                        raise ValueError("unexpected CPU placement")
                elif (
                    place["backend"] != "metal"
                    or place["fallback"]
                    or place["library_sha256"] != report["probe"]["library_sha256"]
                    or place.get("storage", "single") != mode
                    or not place["dispatches"]
                ):
                    raise ValueError("unexpected Metal placement")
                if reference is None:
                    reference = result
                    if len(result["frames"]) != 1600 or result["arrivals"] != [
                        {"arrival_us": 28750, "contact": 10, "generation": 1}
                    ]:
                        raise ValueError("invalid CPU reference")
                error = validate(result, reference)
                digest = hashlib.sha256(
                    json.dumps(result, sort_keys=True).encode()
                ).hexdigest()
                if digests.setdefault(mode, digest) != digest:
                    raise ValueError("repeat changed trajectory")
                report["samples"].append(
                    {
                        "trial": trial,
                        "mode": mode,
                        "warmup": not trial,
                        "wall_ns": wall,
                        "gpu_seconds": place.get("gpu_seconds"),
                        "commands": place.get("command_buffers", 0),
                        "dispatches": place.get("dispatches", 0),
                        "peak_buffer_bytes": place.get("peak_buffer_bytes"),
                        "max_absolute_mV": error,
                    }
                )
    if digests["private"] != digests["shared"]:
        raise ValueError("storage mode changed trajectory")
    report["trajectory_sha256"] = digests
    report["summary"] = {}
    for mode in MODES:
        samples = [s for s in report["samples"] if s["mode"] == mode and s["trial"]]
        wall = [s["wall_ns"] / 1e6 for s in samples]
        gpu = [s["gpu_seconds"] * 1000 for s in samples if s["gpu_seconds"] is not None]
        report["summary"][mode] = {
            "median_ms": statistics.median(wall),
            "min_ms": min(wall),
            "max_ms": max(wall),
            "median_gpu_ms": statistics.median(gpu) if len(gpu) == len(wall) else None,
        }
    return report


if __name__ == "__main__":
    evidence = measure(Path(sys.argv[1]).resolve())
    with Path(sys.argv[2]).open("x") as output:
        json.dump(evidence, output, indent=2)
        output.write("\n")
    print(json.dumps(evidence["summary"], indent=2))
