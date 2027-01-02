"""Installed LIF crossover. See docs/neuro/crossover.md for the fixed design."""

import hashlib
import itertools
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LIMITS = {
    "voltage_mV": 0.005,
    "current_pA": 0.002,
    "injected_fC": 0.0001,
    "crossing_us": 5,
}
MODES = tuple(itertools.product((0, 8, 128), (False, True)))
ROUNDS = 12
TICKS = 192


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def recipes(template):
    def cell(i):
        return [7, 1, i]

    def make(n, sources, links, amplitude):
        doc = json.loads(template)
        doc["clock"].update(interval_us=125, horizon_us=24000)
        doc["until_us"] = 24000
        doc["population"].update(count=n, initial=[-60, "mV"])
        doc["observer"]["cells"] = [cell(0), cell(1)]
        doc["pulses"] = [
            dict(
                doc["pulses"][0],
                id=i + 1,
                target=cell(i),
                end_us=125,
                current=[30000, "pA"],
            )
            for i in sources
        ]
        doc["contacts"] = [
            dict(
                doc["contacts"][0],
                id=j + 1,
                **{"from": cell(a), "to": cell(b)},
                amplitude=[amplitude, "pA"],
            )
            for j, (a, b) in enumerate(links)
        ]
        return doc

    for n in (257, 4096, 65536):
        yield f"P01-{n}-independent", make(n, [0], [], 80)
        ring = min(4096, n)
        yield (
            f"P01-{n}-ring{ring}",
            make(n, [0], [(i, (i + 1) % ring) for i in range(ring)], 80),
        )
    pool = [0, *range(17, 116)]
    for fan in (8, 64, 256):
        links = [
            (pool[(i * 7 + j) % 100], i + 1) for i in range(16) for j in range(fan)
        ]
        for active in (0, 1, 10, 100):
            yield f"P02-f{fan}-a{active}", make(116, pool[:active], links, 0.5)


def compare(ref, out):
    errors = dict.fromkeys(LIMITS, 0.0)

    def check(k, x, y):
        for a, b in zip(x, y, strict=True):
            d = abs(a - b)
            require(d <= LIMITS[k], f"{k} error {d}")
            errors[k] = max(d, errors[k])

    for k in ("arrivals", "dropped", "phase", "start_us"):
        require(ref[k] == out[k], k)
    for a, b in zip(ref["emissions"], out["emissions"], strict=True):
        require(
            (a["cell"], a["emission_us"]) == (b["cell"], b["emission_us"]), "spike bin"
        )
        check("crossing_us", [a["crossing_us"]], [b["crossing_us"]])
    for a, b in zip(ref["frames"], out["frames"], strict=True):
        require(a["time_us"] == b["time_us"], "clock")
        for k in ("voltage_mV", "injected_fC"):
            check(k, a[k], b[k])
    a, b = (r["checkpoint"]["body"] for r in (ref, out))
    require(a.keys() == b.keys(), "state schema")
    for k in a:
        if k in LIMITS:
            check(k, a[k], b[k])
        else:
            require(a[k] == b[k], k)
    return errors


def negative(prefix, tmp, tools, doc):
    # Keep a valid library and both probe functions. Remove only the gather name.
    source = ROOT / "compute/metal"
    shader = tmp / "without.metal"
    shader.write_text(
        (source / "point.metal").read_text().replace("point_gather_v1", "absent_gather")
    )
    subprocess.run(
        [
            tools / "metal",
            "-I",
            source,
            f"-fmodules-cache-path={tmp}/cache",
            "-c",
            shader,
            "-o",
            tmp / "test.air",
        ],
        check=True,
    )
    subprocess.run(
        [tools / "metallib", tmp / "test.air", "-o", tmp / "point.metallib"], check=True
    )
    for exe in ("biosphere", "biosphere-point-metal"):
        shutil.copy2(prefix / "bin" / exe, tmp / exe)
    path = tmp / "negative.json"
    path.write_text(
        json.dumps(
            dict(doc, precision="fp32", metal_batch={"storage": "private", "ticks": 8})
        )
    )
    p = subprocess.run(
        [tmp / "biosphere", "substrate", path, "--backend", "metal"],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    require(
        p.returncode == 2
        and not p.stdout
        and "missing Metal kernel point_gather_v1" in p.stderr,
        p.stderr,
    )
    return p.stderr.strip()


def summarize(rows):
    data = {}
    for mode in sorted({r["mode"] for r in rows}):
        group = [r for r in rows if r["mode"] == mode and r["round"] > 0]
        require([r["round"] for r in group] == list(range(1, ROUNDS + 1)), mode)
        stats = {}
        for key in ("wall_ms", "cli_ms", "gpu_ms", "render_ms", "batch_ms"):
            values = [r[key] for r in group if r[key] is not None]
            if values:
                stats[key] = [
                    round(v, 4)
                    for v in (min(values), statistics.median(values), max(values))
                ]
        data[mode] = stats
    return data


def run(prefix, output, tools):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from PySide6 import __version__
    from PySide6.QtWidgets import QApplication, QSlider

    from runtime.neuro_window import Recording

    app = QApplication([])
    plot = Recording(QSlider())
    plot.resize(640, 360)
    exceptions = []
    sys.excepthook = lambda kind, exc, tb: (
        exceptions.append(str(exc)),
        sys.__excepthook__(kind, exc, tb),
    )
    cli = prefix / "bin/biosphere"
    worker = cli.parent / "biosphere-point-metal"
    shader = cli.parent / "point.metallib"
    fixture = prefix / "share/biosphere/examples/neuro-lif.json"

    def probe():
        p = json.loads(subprocess.check_output([worker, "--probe"], timeout=30))
        require(
            not p["fallback"] and p["library_sha256"] == digest(shader.read_bytes()),
            "probe",
        )
        return p

    workloads = list(recipes(fixture.read_bytes()))
    output.mkdir()
    report = {
        "probe": probe(),
        "qt": __version__,
        "limits": LIMITS,
        "sha256": {
            f.name: digest(f.read_bytes())
            for f in (
                cli,
                worker,
                shader,
                fixture,
                Path(__file__),
                Path(sys.modules[Recording.__module__].__file__),
            )
        },
        "deferred": {
            "P01-262144": "65536 cell limit",
            "P01-65536-full-ring": "4096 contact limit",
            "AdEx": "model unavailable",
            "P02-push-vs-pull": "single resident algorithm",
        },
        "cases": {},
    }
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        report["missing_kernel"] = negative(prefix, tmp, tools, workloads[0][1])
        path = tmp / "config.json"
        for name, doc in workloads:
            print(name, flush=True)
            n = doc["population"]["count"]
            m = len(doc["contacts"])
            pulses = len(doc["pulses"])
            require(
                n <= 65536
                and m <= 4096
                and (TICKS + 2 * pulses) * (n + m + pulses) <= 16000000,
                "admission",
            )
            rows = []
            case = {
                "cells": n,
                "contacts": m,
                "sources": pulses,
                "recipe_sha256": digest(json.dumps(doc, sort_keys=True).encode()),
                "errors": dict.fromkeys(LIMITS, 0.0),
                "placement": {},
                "rows": rows,
            }
            report["cases"][name] = case
            reference = None
            states = {}
            for trial in range(ROUNDS + 1):
                off = max(0, trial - 1) % len(MODES)
                for chunk, preview in MODES[off:] + MODES[:off]:
                    config = doc.copy()
                    args = [cli, "substrate", path]
                    if chunk:
                        config.update(
                            precision="fp32",
                            metal_batch={"ticks": chunk, "storage": "private"},
                        )
                        args += ["--backend", "metal"]
                    path.write_text(json.dumps(config))
                    mode = (f"m{chunk}" if chunk else "cpu") + (
                        "-plot" if preview else ""
                    )
                    start = time.perf_counter_ns()
                    raw = subprocess.check_output(args, timeout=45)
                    end = time.perf_counter_ns()
                    result = json.loads(raw)
                    decoded = time.perf_counter_ns()
                    if preview:
                        plot.load({"original": result}, None)
                        require(not plot.grab().isNull() and not exceptions, exceptions)
                    stop = time.perf_counter_ns()
                    p = result["placement"]
                    require(
                        p["backend"] == ("metal" if chunk else "cpu")
                        and not p.get("fallback"),
                        "placement",
                    )
                    if chunk:
                        require(
                            p["role"] == "resident"
                            and p["storage"] == "private"
                            and p["ticks_per_buffer"] == chunk
                            and p["library_sha256"] == report["probe"]["library_sha256"]
                            and p["command_buffers"] == 1 + math.ceil(TICKS / chunk)
                            and p["dispatches"] == TICKS * (2 if m else 1),
                            "batch",
                        )
                    if reference is None:
                        reference = result
                        require(
                            len(result["frames"]) == TICKS and not result["dropped"],
                            "trace",
                        )
                        fired = {v["target"][2] for v in doc["pulses"]}
                        require(
                            sorted(
                                (e["cell"], e["emission_us"])
                                for e in result["emissions"]
                            )
                            == [(i, 125) for i in sorted(fired)],
                            "drive",
                        )
                        expected = [
                            c["id"] for c in doc["contacts"] if c["from"][2] in fired
                        ]
                        require(
                            [
                                (e["contact"], e["arrival_us"])
                                for e in result["arrivals"]
                            ]
                            == [(i, 1125) for i in expected],
                            "delivery",
                        )
                        case["arrivals"] = len(expected)
                    errors = compare(reference, result)
                    for k, v in errors.items():
                        case["errors"][k] = max(case["errors"][k], v)
                    fingerprint = digest(
                        json.dumps(
                            [
                                result[k]
                                for k in (
                                    "checkpoint",
                                    "emissions",
                                    "arrivals",
                                    "frames",
                                )
                            ]
                        ).encode()
                    )
                    require(
                        states.setdefault(bool(chunk), fingerprint) == fingerprint,
                        "preview or batch changed output",
                    )
                    placement = {
                        k: v
                        for k, v in p.items()
                        if k not in ("gpu_seconds", "elapsed_ns")
                    }
                    require(
                        case["placement"].setdefault(str(chunk), placement)
                        == placement,
                        "placement changed",
                    )
                    rows.append(
                        {
                            "round": trial,
                            "mode": mode,
                            "wall_ms": (stop - start) / 1e6,
                            "cli_ms": (end - start) / 1e6,
                            "render_ms": (stop - decoded) / 1e6 if preview else None,
                            "gpu_ms": p["gpu_seconds"] * 1000 if chunk else None,
                            "batch_ms": p["elapsed_ns"] / 1e6 if chunk else None,
                        }
                    )
            case["summary"] = summarize(rows)
            case["trace_sha256"] = {"cpu": states[False], "metal": states[True]}
            (output / "measurements.json").write_text(json.dumps(report) + "\n")
        report["end_probe"] = probe()
        (output / "measurements.json").write_text(json.dumps(report) + "\n")
    sys.excepthook = sys.__excepthook__
    app.quit()


if __name__ == "__main__":
    run(*(Path(x).resolve() for x in sys.argv[1:]))
