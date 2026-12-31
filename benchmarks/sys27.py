"""Run or reconcile all eight SYS27 cost workloads from one Release build."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import batch
import cadence
import coupled
import grids
import growth
import uneven

NAMES = ("grids", "rewrites", "growth", "batch", "cadence", "coupled", "uneven")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_grids(report, rewrites, backends):
    points = report["points"]
    sizes = grids.REWRITES if rewrites else grids.POINTS
    expected = [
        (kind, size, backend)
        for kind, values in sizes.items()
        for size in values
        for backend in backends
    ]
    require(len(points) == len(expected), "incomplete grid or rewrite matrix")
    for p, (kind, size, backend) in zip(points, expected, strict=True):
        require(p["backend"] == backend and p["process_ns"] > 0, "invalid point")
        if rewrites:
            require(
                (p["id"], p["shape"], p["edges"], p["precision"]) == ("B03", kind, size, "uint32"),
                "wrong rewrite fixture",
            )
        else:
            profile = ("B01", "uint8") if kind == "life" else ("B02", "float32x2")
            require(
                (p["id"], p["precision"]) == profile
                and p["steps"] == 8
                and (p["width"], p["height"]) == (size, 131 if size == 127 else size),
                "wrong grid fixture",
            )
        require(grids.summarize(p) == p["summary"], "invalid grid summary")
    require(report["comparison"] == grids.comparison(points), "invalid crossover")


def check_growth(report, backends):
    expected = [
        (kind, cap, b)
        for kind in ("doubling", "recursive")
        for cap in growth.CAPS
        for b in (backends if kind == "doubling" else ["cpu"])
    ]
    parents = {}
    for p, (kind, cap, backend) in zip(report["points"], expected, strict=True):
        require((p["kind"], p["cap"], p["backend"]) == (kind, cap, backend), "wrong B04 matrix")
        recursive = kind == "recursive"
        depth = ((cap - 1) // 2 if recursive else cap).bit_length() - 1
        live = 2 ** (depth + 1) + 1 if recursive else 2**depth
        checkpoint = 32 + 20 * (live - 1) if recursive else 28 + 16 * live
        payload = live * (32 if recursive else 48)
        forecast = p["forecast"]
        require(
            p["child_cap"] == 2 * live - int(recursive)
            and forecast["generation"] == depth
            and forecast["nodes" if recursive else "edges"] == live
            and forecast["stop_reason"] == ("node_cap" if recursive else "edge_capacity")
            and forecast["checkpoint_bytes"] == checkpoint
            and forecast["peak_live_bytes"] == payload,
            "invalid B04 forecast",
        )
        require(len(p["trials"]) == 6, "missing B04 trials")
        for t in [p["cold"], p["warmup"], *p["trials"]]:
            pair = (t["parent_sha256"], t["child_sha256"])
            require(
                pair == parents.setdefault((kind, cap), pair)
                and all(re.fullmatch("[a-f0-9]{64}", s) for s in pair)
                and pair[1] == p["uninterrupted_sha256"]
                and pair[0] != pair[1]
                and (t["live"], t["checkpoint_bytes"], t["peak_live_bytes"])
                == (live, checkpoint, payload)
                and all(type(t[k]) is int and t[k] > 0 for k in growth.METRICS),
                "invalid B04 recovery",
            )
        require(
            p["summary"] == {k: grids.spread([t[k] for t in p["trials"]]) for k in growth.METRICS},
            "invalid B04 summary",
        )


def verify(reports):
    first = reports["grids"]
    accelerator = first["accelerator"]
    require(
        accelerator in (None, "metal", "cuda", "rocm")
        and first["build"]["build_type"] == "Release"
        and (not accelerator or first["build"]["probe"] == accelerator),
        "invalid Release profile",
    )
    backends = ["cpu"] + ([accelerator] if accelerator else [])
    for name in NAMES:
        r = reports[name]
        require(
            r["schema"] == f"biosphere.{name}.v1"
            and r["status"] == "complete"
            and r["wall_ns"] > 0
            and r["flags"]
            and r["cpu"] not in ("", "unknown")
            and r["accelerator"] == (None if name in ("batch", "uneven") else accelerator)
            and all(r[k] == first[k] for k in ("build", "cpu", "machine", "os")),
            "incompatible or incomplete " + name,
        )
    check_grids(first, False, backends)
    check_grids(reports["rewrites"], True, backends)
    check_growth(reports["growth"], backends)
    batch.verify_measurements(reports["batch"])
    cadence.verify(reports["cadence"])
    coupled.verify(reports["coupled"])
    uneven.verify(reports["uneven"])


def index(folder, display):
    raw = {name: (folder / f"{name}.json").read_bytes() for name in NAMES}
    reports = {key: json.loads(value) for key, value in raw.items()}
    verify(reports)
    first = reports["grids"]
    require(all(r["flags"] == first["flags"] for r in reports.values()), "compiler flags differ")
    binaries = {}

    def pin(name, value):
        require(
            re.fullmatch("[a-f0-9]{64}", value) and binaries.setdefault(name, value) == value,
            f"{name} changed",
        )

    for suite in ("growth", "batch"):
        for name, value in reports[suite]["binaries"].items():
            pin(name, value)
    for suite in ("grids", "rewrites"):
        for point in reports[suite]["points"]:
            engine = {"B01": "life", "B02": "field", "B03": "hypergraph"}[point["id"]]
            suffix = "" if point["backend"] == "cpu" else "-" + point["backend"]
            pin("biosphere-" + engine + suffix, point["worker_sha256"])
    for backend, value in reports["cadence"]["binaries"].items():
        pin("biosphere-life" + ("" if backend == "cpu" else "-" + backend), value)
    require(
        reports["growth"]["binaries"]["biosphere"] == reports["batch"]["binaries"]["biosphere"]
        and reports["cadence"]["binaries"]["cpu"] == reports["batch"]["binaries"]["biosphere-life"],
        "missing shared binary",
    )
    return {
        "schema": "biosphere.sys27-cost.v1",
        "display": display,
        "cpu": first["cpu"],
        "accelerator": first["accelerator"],
        "build": first["build"],
        "os": first["os"],
        "wall_ns": sum(r["wall_ns"] for r in reports.values()),
        "sha256": {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()},
        "investigate": {name: r["investigate"] for name, r in reports.items() if r["investigate"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--run", type=Path, metavar="BUILD")
    parser.add_argument("--accelerator", choices=["metal", "cuda", "rocm"])
    parser.add_argument("--display", choices=["virtual", "physical"])
    args = parser.parse_args()
    manifest = args.folder / "cost.json"
    if args.run:
        if not args.display:
            parser.error("declare the viewer display")
        args.folder.mkdir()
        for name in NAMES:
            script = "grids" if name == "rewrites" else name
            cmd = [
                sys.executable,
                "-B",
                HERE / f"{script}.py",
                args.run,
                args.folder / f"{name}.json",
            ]
            if name == "rewrites":
                cmd.append("--rewrites")
            if args.accelerator and name not in ("batch", "uneven"):
                cmd.extend(["--accelerator", args.accelerator])
            subprocess.run(cmd, check=True)
        with manifest.open("x") as stream:
            json.dump(index(args.folder, args.display), stream, indent=2)
            stream.write("\n")
    recorded = json.loads(manifest.read_bytes())
    require(
        recorded["display"] in ("physical", "virtual")
        and recorded == index(args.folder, recorded["display"]),
        "cost receipt mismatch",
    )
    if args.display:
        require(recorded["display"] == args.display, "display mismatch")
    if args.accelerator:
        require(recorded["accelerator"] == args.accelerator, "backend mismatch")
    print("Verified B01–B08", recorded["cpu"], recorded["display"], "display")


if __name__ == "__main__":
    main()
