"""Follow-up independent-cell bracket and one-tick launch baseline, preview off."""

import json
import math
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from neuro_crossover import LIMITS, ROUNDS, compare, digest, recipes, require, summarize

COUNTS = (8192, 12288, 16384, 20480, 24576, 32768)


def run(prefix, destination):
    cli = prefix / "bin/biosphere"
    worker = cli.parent / "biosphere-point-metal"
    shader = cli.parent / "point.metallib"
    fixture = prefix / "share/biosphere/examples/neuro-lif.json"

    def probe():
        return json.loads(subprocess.check_output([worker, "--probe"], timeout=30))

    base = next(recipes(fixture.read_bytes()))[1]
    files = (
        cli,
        worker,
        shader,
        fixture,
        Path(__file__),
        Path(__file__).with_name("neuro_crossover.py"),
    )
    report = {
        "sha256": {p.name: digest(p.read_bytes()) for p in files},
        "probe": probe(),
        "limits": LIMITS,
        "cases": {},
    }
    with TemporaryDirectory() as folder, destination.open("x") as stream:
        path = Path(folder) / "study.json"
        for n, ticks in [(257, 1), *((n, 192) for n in COUNTS)]:
            print(n, ticks, flush=True)
            doc = dict(
                base, population=dict(base["population"], count=n), until_us=ticks * 125
            )
            rows = []
            errors = dict.fromkeys(LIMITS, 0.0)
            ref = None
            for trial in range(ROUNDS + 1):
                for metal in (
                    (True, False) if trial and trial % 2 == 0 else (False, True)
                ):
                    args = [cli, "substrate", path]
                    config = doc.copy()
                    if metal:
                        args += ["--backend", "metal"]
                        config.update(
                            precision="fp32",
                            metal_batch={"ticks": 128, "storage": "private"},
                        )
                    path.write_text(json.dumps(config))
                    start = time.perf_counter_ns()
                    raw = subprocess.check_output(args, timeout=45)
                    end = time.perf_counter_ns()
                    result = json.loads(raw)
                    stop = time.perf_counter_ns()
                    if ref is None:
                        ref = result
                    for key, value in compare(ref, result).items():
                        errors[key] = max(errors[key], value)
                    p = result["placement"]
                    require(
                        len(result["frames"]) == ticks
                        and len(result["emissions"]) == 1,
                        "work",
                    )
                    require(
                        p["backend"] == ("metal" if metal else "cpu")
                        and not p.get("fallback"),
                        "placement",
                    )
                    if metal:
                        require(
                            p["library_sha256"] == report["sha256"][shader.name]
                            and p["role"] == "resident"
                            and p["storage"] == "private"
                            and p["ticks_per_buffer"] == 128
                            and p["command_buffers"] == 1 + math.ceil(ticks / 128)
                            and p["dispatches"] == ticks,
                            "resident",
                        )
                    rows.append(
                        {
                            "mode": "m128" if metal else "cpu",
                            "round": trial,
                            "wall_ms": (stop - start) / 1e6,
                            "cli_ms": (end - start) / 1e6,
                            "render_ms": None,
                            "gpu_ms": 1000 * p["gpu_seconds"] if metal else None,
                            "batch_ms": p["elapsed_ns"] / 1e6 if metal else None,
                        }
                    )
            report["cases"][str(n)] = {
                "ticks": ticks,
                "recipe_sha256": digest(json.dumps(doc, sort_keys=True).encode()),
                "errors": errors,
                "rows": rows,
                "summary": summarize(rows),
            }
        report["end_probe"] = probe()
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    run(*(Path(x).resolve() for x in sys.argv[1:]))
