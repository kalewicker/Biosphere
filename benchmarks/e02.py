"""E02 portable, data-only checkpoint exchange. Requires Python 3.10+ and local workers."""
import argparse
import base64
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
ORACLE = json.loads((FIXTURES / "expected.json").read_bytes())
BOUNDS = json.loads((FIXTURES / "field_bounds.json").read_bytes())
BACKENDS = ("cpu", "metal", "cuda", "rocm")
# example, worker, extension, exchange point, final committed state
WORLDS = {"L1": ("life", "life", "life", 4, 48),
          "F1": ("gray-scott", "field", "field", 1, 16),
          "H1": ("hypergraph", "hypergraph", "hg", 1, 2)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def profile():
    files = [Path(__file__), FIXTURES / "expected.json", FIXTURES / "field_bounds.json"]
    files.extend(ROOT / "examples" / (name + ".yaml") for name, *_ in WORLDS.values())
    return sha(canonical([WORLDS, *[sha(p.read_bytes()) for p in files]]))


def save(path, kind, data):
    payload = dict(format="E02-" + kind + "-v1", profile=profile(), **data)
    envelope = dict(payload=payload, sha256=sha(canonical(payload)))
    with path.open("x", encoding="utf-8") as f:
        json.dump(envelope, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def load(path, kind):
    with path.open("rb") as f:
        raw = f.read(131073)
    require(len(raw) <= 131072, "exchange file too large")
    envelope = json.loads(raw)
    payload = envelope["payload"]
    require(sha(canonical(payload)) == envelope["sha256"], "exchange digest mismatch")
    require(payload["format"] == "E02-" + kind + "-v1" and payload["profile"] == profile(),
            "incompatible exchange format or fixture profile")
    return payload


def host():
    return dict(system=platform.system(), release=platform.release(), machine=platform.machine())


def expected_graph(t):
    graph = ORACLE["graph"]
    rows = dict(graph["input" if t == 0 else "output"])
    if t == 2:
        # The only new winning pair after the frozen first batch is (10,30).
        rows.update({"10": [0, 5, 2], "30": [2, 3, 6]})
    header = struct.pack("<8s5I", b"BSHGRF01", 0, t, 51, (0, 2, 3)[t], 5)
    return header + b"".join(struct.pack("<4I", int(k), *rows[k]) for k in sorted(rows, key=int))


def oracle(world, tick, raw):
    if world == "L1":
        cells = bytearray(99)
        for x, y in ORACLE["torus"][tick]:
            cells[y*11+x] = 1
        expected = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, 1, tick) + cells
        require(raw == expected, f"L1 grid mismatch at tick {tick}")
    elif world == "H1":
        require(raw == expected_graph(tick), f"H1 state mismatch at batch {tick}")
    else:
        header = struct.pack("<8sIIIffff", b"BSGRAY01", 9, 7, tick, .16, .08, .035, .065)
        require(len(raw) == 540 and raw.startswith(header), f"invalid F1 header at {tick}")
        values = struct.unpack_from("<126f", raw, 36)
        require(all(map(math.isfinite, values)), f"nonfinite F1 value at {tick}")
        if str(tick) in ORACLE["field"]:
            ref = itertools.chain.from_iterable(ORACLE["field"][str(tick)])
            worst = fraction = 0.
            for i, (actual, target) in enumerate(zip(values, ref, strict=True)):
                error = abs(actual-target)
                bound = BOUNDS["absolute"] + BOUNDS["relative"]*abs(target)
                require(error <= bound, f"F1 step {tick} cell {i//2} channel {i%2} exceeds bound")
                worst, fraction = max(worst, error), max(fraction, error/bound)
            return dict(values=len(values), max_abs=worst, max_bound_fraction=fraction)
    return None


def placement(world, backend, info, steps):
    kernel = {"L1": "cpu_life" if backend == "cpu" else "life_step",
              "F1": "gray_scott", "H1": "swap_middle"}[world]
    require(info["policy"] == "require" and info["kernel"] == kernel and
            info["device"] and info["runtime"], f"{world} missing required placement")
    require((info["device"] == "host CPU") == (backend == "cpu"), "device/backend mismatch")
    if world == "H1":
        require(info["dispatches"] == steps*(1 if backend == "cpu" else 4),
                "wrong H1 dispatch count")
    else:
        require(info["completed_steps"] == steps, "wrong completed step count")
    if world == "L1":
        require(info["count_backend"] == backend and info["count_samples"] == steps+1,
                "wrong Life count placement")


def execute(directory, backend, world, stop, checkpoint=None):
    example, engine, ext, point, _ = WORLDS[world]
    # No executable path, recipe, parameters or output name comes from the exchange file.
    worker = directory / ("biosphere-" + engine + ("" if backend == "cpu" else "-" + backend))
    require(worker.is_file(), f"required worker unavailable: {worker.name}")
    binary = sha(worker.read_bytes())
    recipe = ROOT / "examples" / (example + ".yaml")
    plan = json.loads(subprocess.check_output([directory / "biosphere", "plan", recipe], timeout=30))
    row = plan["jobs"][0]
    model = plan["models"][row["model_sha256"]]
    record = plan["recipe"]["record"]
    record["checkpoint_every"] = 1
    if world == "L1":
        for obs in record["observations"]:
            obs["every"] = 1
    start = point if checkpoint is not None else 0
    job = dict(protocol=1, backend=backend, binary_sha256=binary, model=model, record=record,
               seed=row["seed"], stop=stop, run_id=sha(canonical([world, backend, model])))
    if checkpoint is not None:
        job["restore"] = dict(tick=start, sha256=sha(checkpoint))
    job["attempt_id"] = sha(canonical(job))
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        out = root / "output"
        out.mkdir()
        if checkpoint is not None:
            (root / ("restore." + ext)).write_bytes(checkpoint)
        request = root / "input.json"
        request.write_bytes(canonical(job))
        proc = subprocess.run([worker, request, out], capture_output=True, text=True, timeout=45)
        require(proc.returncode == 0, f"{worker.name} exit {proc.returncode}: {proc.stderr[:250]}")
        trace = json.loads((out / "evidence.json").read_bytes())
        result = json.loads((out / "result.json").read_bytes())
        require(result["attempt_id"] == job["attempt_id"] and result["run_id"] == job["run_id"],
                "unexpected result identity")
        require(trace["backend"] == backend and trace["start"] == start, "worker placement/start mismatch")
        placement(world, backend, trace["placement"], stop-start)
        ticks = list(range(start, stop+1))
        require(trace["checkpoints"] == ticks, "missing checkpoint")
        hashes, frames = [], []
        for tick in ticks:
            raw = (out / f"{tick}.{ext}").read_bytes()
            hashes.append(sha(raw))
            frames.append(raw)
            require(hashes[-1] == trace["sha256"][str(tick)], "worker digest mismatch")
            if checkpoint is not None and tick == point:
                require(raw == checkpoint, "restore changed logical state")
            metrics = oracle(world, tick, raw)
            if world == "F1":
                require(trace["precision"] == "fp32" and trace["centers"][tick-start] ==
                        list(struct.unpack_from("<ff", raw, 36+31*8)), "field center mismatch")
            if world == "H1" and tick < stop:
                detail = json.loads((out / f"{tick}.matches.json").read_bytes())
                pairs = ([[10, 20], [10, 30], [40, 50]] if tick == 0 else [[10, 30]])
                wins = ORACLE["graph"]["accepted"] if tick == 0 else pairs
                require(detail["candidates"] == pairs and detail["accepted"] == wins and
                        detail["rejected"] == [p for p in pairs if p not in wins], "wrong H1 claims")
        if world == "L1":
            require(trace["counts"] == [len(ORACLE["torus"][t]) for t in ticks], "wrong L1 counts")
            endpoint = trace["counts"][-1]
        elif world == "F1":
            endpoint = trace["centers"][-1][1]
        else:
            endpoint = (0, 2, 3)[stop]
            require(trace["end"] == stop and trace["total_rewrites"] == endpoint, "wrong H1 endpoint")
        require(result["value"] == endpoint, "incorrect result")
        return frames, dict(backend=backend, worker_sha256=binary, placement=trace["placement"],
                         sha256=hashes[-1], trajectory_sha256=sha(canonical(hashes)),
                         frames=len(ticks), field_error=metrics)


def validate_run(world, backend, run, start, stop, raw):
    require(run["backend"] == backend and run["frames"] == stop-start+1,
            f"{world} inconsistent backend or frame count")
    placement(world, backend, run["placement"], stop-start)
    require(run["sha256"] == sha(raw), f"{world} checkpoint digest mismatch")
    require(run["field_error"] == oracle(world, stop, raw), "inconsistent oracle metrics")
    for key in ("worker_sha256", "trajectory_sha256"):
        require(len(run[key]) == 64 and len(bytes.fromhex(run[key])) == 32, "invalid digest")


def unpack(bundle):
    source = bundle["source"]
    require(source in BACKENDS and set(bundle["exports"]) == set(WORLDS), "invalid source or worlds")
    decoded = {}
    for world, entry in bundle["exports"].items():
        point = WORLDS[world][3]
        require(entry["point"] == point, "wrong exchange point")
        raw = base64.b64decode(entry["data"], validate=True)
        validate_run(world, source, entry["run"], 0, point, raw)
        decoded[world] = raw
    return decoded


def export(directory, source, output):
    bundle = dict(source=source, host=host(), exports={})
    for world, (_, _, _, point, _) in WORLDS.items():
        frames, run = execute(directory, source, world, point)
        raw = frames[-1]
        bundle["exports"][world] = dict(point=point, data=base64.b64encode(raw).decode(), run=run)
    unpack(bundle)
    save(output, "export", bundle)
    print(f"Exported {source} to {output}")


def verify(directory, path, destination, output):
    bundle = load(path, "export")
    states = unpack(bundle)
    receipt = dict(bundle=bundle, destination=destination, host=host(), cases={})
    passed = True
    for world, raw in states.items():
        point, end = WORLDS[world][-2:]
        try:
            # The zero-work import must finish and match before the continuation is launched.
            restored, probe = execute(directory, destination, world, point, raw)
            frames, run = execute(directory, destination, world, end, restored[0])
            require(probe["worker_sha256"] == run["worker_sha256"], "worker changed during test")
            case = dict(status="passed", probe=probe, continuation=run,
                        frames=[base64.b64encode(f).decode() for f in frames])
        except (ValueError, KeyError, OSError, TypeError, IndexError, subprocess.SubprocessError) as error:
            passed = False
            case = dict(status="failed", error=str(error))
        receipt["cases"][world] = case
        print(bundle["source"], "->", destination, world, case["status"], case.get("error", ""))
    save(output, "receipt", receipt)
    return passed


def compare_field(trajectories):
    # Compare continuations from the very same export. Bit differences are diagnostic.
    differences = {}
    for (src, dst), frames in trajectories.items():
        if src == dst or (src, src) not in trajectories:
            continue
        differing, maximum = [], 0.
        for step, (a, b) in enumerate(zip(trajectories[src, src], frames, strict=True), 1):
            if a != b:
                differing.append(step)
                maximum = max(maximum, max(abs(x-y) for x, y in zip(
                    struct.unpack_from("<126f", a, 36), struct.unpack_from("<126f", b, 36))))
        differences[src + "/" + dst] = dict(first_step=differing[0] if differing else None,
                                            differing_steps=len(differing), max_abs=maximum)
    return differences


def matrix(paths):
    rows = {}
    bundles = {}
    workers = {}
    fields = {}
    for path in paths:
        receipt = load(path, "receipt")
        bundle = receipt["bundle"]
        states = unpack(bundle)
        src, dst = bundle["source"], receipt["destination"]
        require(dst in BACKENDS and set(receipt["cases"]) == set(WORLDS), "invalid destination or cases")
        bundle_id = sha(canonical(bundle))
        require(bundles.setdefault(src, bundle_id) == bundle_id, f"mixed {src} exports")
        for world, case in receipt["cases"].items():
            key = (src, dst, world)
            require(key not in rows, f"duplicate case {key}")
            if case["status"] == "failed":
                rows[key] = dict(status="failed", error=case["error"])
                continue
            require(case["status"] == "passed", "invalid result status")
            point, end = WORLDS[world][-2:]
            probe, run = case["probe"], case["continuation"]
            validate_run(world, dst, probe, point, point, states[world])
            frames = [base64.b64decode(f, validate=True) for f in case["frames"]]
            require(len(frames) == end-point+1 and frames[0] == states[world],
                    "continuation does not start from the exported checkpoint")
            require(probe["trajectory_sha256"] == sha(canonical([sha(states[world])])) and
                    run["trajectory_sha256"] == sha(canonical([sha(f) for f in frames])),
                    "trajectory digest mismatch")
            for tick, frame in enumerate(frames, point):
                oracle(world, tick, frame)
            validate_run(world, dst, run, point, end, frames[-1])
            require(probe["placement"]["device"] == run["placement"]["device"] and
                    probe["placement"]["runtime"] == run["placement"]["runtime"], "import device changed")
            if world == "F1":
                fields[src, dst] = frames
            require(probe["worker_sha256"] == run["worker_sha256"], "inconsistent import worker")
            for backend, machine, execution in [(src, bundle["host"], bundle["exports"][world]["run"]),
                                                (dst, receipt["host"], run)]:
                identity = dict(host=machine, device=execution["placement"]["device"],
                                runtime=execution["placement"]["runtime"],
                                worker_sha256=execution["worker_sha256"])
                name = backend + "/" + world
                require(workers.setdefault(name, identity) == identity, f"mixed workers for {name}")
            rows[key] = dict(status="passed", restored_sha256=probe["sha256"],
                             final_sha256=run["sha256"], frames=run["frames"],
                             trajectory_sha256=run["trajectory_sha256"], field_error=run["field_error"])
    cases = {"/".join(k): rows.get(k, {"status": "unstarted"})
             for k in itertools.product(BACKENDS, BACKENDS, WORLDS)}
    totals = {s: sum(c["status"] == s for c in cases.values())
              for s in ("passed", "failed", "unstarted")}
    print("E02", totals)
    return dict(totals=totals, cases=cases, exports=bundles, workers=workers,
                field_vs_same_backend=compare_field(fields), bounds=BOUNDS,
                points={k: v[3] for k, v in WORLDS.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("export", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("--bin", type=Path, required=True, help="local Biosphere executable directory")
        sub.add_argument("backend", choices=BACKENDS)
        if name == "verify":
            sub.add_argument("bundle", type=Path)
        sub.add_argument("output", type=Path)
    sub = commands.add_parser("matrix")
    sub.add_argument("output", type=Path)
    sub.add_argument("receipts", type=Path, nargs="+")
    sub.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    require(not args.output.exists(), "choose a new output file")
    if args.action == "export":
        export(args.bin.resolve(), args.backend, args.output)
        return True
    if args.action == "verify":
        return verify(args.bin.resolve(), args.bundle, args.backend, args.output)
    report = matrix(args.receipts)
    save(args.output, "matrix", report)
    return not report["totals"]["failed"] and (not args.require_complete or report["totals"]["passed"] == 48)


if __name__ == "__main__":
    try:
        sys.exit(0 if main() else 1)
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        sys.exit(f"E02: {exc}")
