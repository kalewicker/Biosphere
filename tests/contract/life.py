"""BS-009 and BS-010. Independent snapshot reader and full-trajectory oracle comparison."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

CLI, WORKER = map(Path, sys.argv[1:3])
BACKEND = sys.argv[3] if len(sys.argv) > 3 else "cpu"
RECEIPT = {"backend": BACKEND, "worker_sha256": hashlib.sha256(WORKER.read_bytes()).hexdigest(),
           "cases": []}
ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "examples/life.yaml"
ORACLE = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())


def call(*args, error=None, executable=CLI):
    proc = subprocess.run([executable, *args], capture_output=True, text=True, timeout=45)
    if error:
        assert proc.returncode != 0 and error in proc.stderr, proc
    else:
        assert proc.returncode == 0, proc


def read(root):
    return json.loads((root / "reports/summary.json").read_bytes())


def output(root, row):
    return root / row["source"] / "output"


def encode(tick, boundary, cells):
    header = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, boundary, tick)
    grid = bytearray(99)
    for x, y in cells:
        grid[11 * y + x] = 1
    return header + grid


def trajectory(root, start, interval):
    summary = read(root)
    assert summary["completed"] == 2 and len(summary["attempts"]) == 2
    assert summary["comparison"] == {"first_count_difference": max(start, 25),
                                     "first_frame_difference": max(start, 28 if interval == 4 else 25)}
    assert [row["value"] for row in summary["runs"]] == [5, 4]
    for row, trace in zip(summary["runs"], summary["life"], strict=True):
        name = row["treatment"]
        reference = ORACLE[name]
        assert trace["backend"] == BACKEND and trace["dispatches"] == 48 - start
        info = trace["placement"]
        assert info["policy"] == "require" and info["count_backend"] == BACKEND
        assert info["completed_steps"] == 48 - start and info["count_samples"] == 49 - start
        assert info["device"] and info["runtime"]
        assert info["kernel"] == ("cpu_life" if BACKEND == "cpu" else "life_step")
        if BACKEND != "cpu":
            assert info["buffer_bytes"] == 202 and info["groups"] * info["group_width"] > 99
        assert summary["attempts"][0]["binary_sha256"] == RECEIPT["worker_sha256"]
        assert trace["counts"] == list(map(len, reference[start:]))
        assert trace["frames"] == list(range(start, 49, interval))
        assert trace["checkpoints"] == list(range(start, 49, 12))
        for tick in trace["frames"]:
            actual = (output(root, row) / f"{tick}.life").read_bytes()
            assert actual == encode(tick, int(name == "torus"), reference[tick]), (name, tick)
            assert hashlib.sha256(actual).hexdigest() == trace["sha256"][str(tick)]


def record(root, interval):
    for row, trace in zip(read(root)["runs"], read(root)["life"], strict=True):
        RECEIPT["cases"].append(dict(treatment=row["treatment"], start=trace["start"],
            interval=interval, grids_checked=len(trace["frames"]), placement=trace["placement"],
            final_grid_sha256=trace["sha256"]["48"], final_count=row["value"]))


def replay(tmp, interval):
    source, child = tmp / f"full{interval}", tmp / f"child{interval}"
    recipe = tmp / f"study{interval}.yaml"
    text = RECIPE.read_text().replace("every: 4", f"every: {interval}")
    recipe.write_text(text.replace("backend: cpu", f"backend: {BACKEND}"))
    call("plan", recipe, "--dry-run")
    call("run", recipe, source)
    trajectory(source, 0, interval)
    call("restore", source, "12", child)
    trajectory(child, 12, interval)
    assert read(child)["restore"]["parent"] == read(source)["campaign_id"]
    for before, after in zip(read(source)["runs"], read(child)["runs"], strict=True):
        for f in output(child, after).glob("*.life"):
            assert f.read_bytes() == (output(source, before) / f.name).read_bytes()
    record(source, interval)
    record(child, interval)
    if BACKEND != "cpu":
        cpu_recipe = tmp / f"cpu{interval}.yaml"
        cpu_recipe.write_text(text)
        cpu = tmp / f"reference{interval}"
        call("run", cpu_recipe, cpu)
        for host, device in zip(read(cpu)["life"], read(source)["life"], strict=True):
            assert host["sha256"] == device["sha256"] and host["counts"] == device["counts"]
    call("restore", source, "4", tmp / "bad", error="no checkpoint")
    path = output(source, read(source)["runs"][0]) / "12.life"
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([1 - raw[-1]]))
    call("restore", source, "12", tmp / "bad", error="digest mismatch")
    assert not (tmp / "bad").exists()
    call("report", source, error="corrupt Life snapshot")
    # Loss of just one final manifest must roll both treatments back together.
    (path.parent / "48.manifest.json").unlink()
    fallback = tmp / f"fallback{interval}"
    call("restore", source, "latest", fallback)
    assert read(fallback)["restore"]["tick"] == 36
    trajectory(fallback, 36, interval)
    call("reindex", child)
    trajectory(child, 12, interval)
    return child


def worker_cases(tmp, child):
    # Construct isolated worker inputs. The original recipe still contains a glider.
    job = json.loads((output(child, read(child)["runs"][1]).parent / "input.json").read_bytes())
    job["record"]["observations"][1]["every"] = 1
    job["stop"] = 14
    block = [(9, 7), (10, 7), (9, 8), (10, 8)]
    blink = [(3, 4), (4, 4), (5, 4)]
    for initial, middle in [([], []), (block, block), (blink, [(4, 3), (4, 4), (4, 5)])]:
        raw = encode(12, 0, initial)
        job["restore"]["sha256"] = hashlib.sha256(raw).hexdigest()
        (tmp / "restore.life").write_bytes(raw)
        (tmp / "input.json").write_text(json.dumps(job))
        out = tmp / f"out-{len(initial)}"
        call(tmp / "input.json", out, executable=WORKER)
        for t, cells in enumerate([initial, middle, initial], 12):
            assert (out / f"{t}.life").read_bytes() == encode(t, 0, cells)
    for raw in [encode(12, 1, []), encode(13, 0, []), encode(12, 0, [])[:-1],
                encode(12, 0, [])[:-1] + b"\x02"]:
        job["restore"]["sha256"] = hashlib.sha256(raw).hexdigest()
        (tmp / "restore.life").write_bytes(raw)
        (tmp / "input.json").write_text(json.dumps(job))
        call(tmp / "input.json", tmp / "bad", executable=WORKER, error="snapshot")


if not __debug__:
    raise RuntimeError("tests require assertions enabled")
with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    replay(tmp, 4)
    worker_cases(tmp, replay(tmp, 1))
    huge = tmp / "huge.yaml"
    huge.write_text(RECIPE.read_text().replace("width: 11", "width: 2147483647"))
    call("run", huge, tmp / "oversize", error="budget exceeded")
    assert not (tmp / "oversize").exists()

    if BACKEND == "cpu":
        # Isolate a CLI with no accelerator binaries. A renamed CPU worker must also fail.
        import shutil
        isolated = tmp / ("biosphere" + CLI.suffix)
        shutil.copy2(CLI, isolated)
        request = tmp / "strict.yaml"
        for backend in ("metal", "cuda", "rocm"):
            text = RECIPE.read_text().replace("backend: cpu", f"backend: {backend}")
            request.write_text(text)
            call("plan", request, error="worker unavailable", executable=isolated)
            call("run", request, tmp / "strict", error="worker unavailable", executable=isolated)
            shutil.copy2(WORKER, tmp / f"biosphere-life-{backend}{WORKER.suffix}")
            call("run", request, tmp / "strict", error="preflight failed", executable=isolated)
            request.write_text(text.replace("width: 11", "width: 60000").replace("device_mib: 128", "device_mib: 1"))
            call("plan", request, error="device buffer budget exceeded", executable=isolated)
            assert not (tmp / "strict").exists()
    if len(sys.argv) > 4:
        RECEIPT["status"] = "passed"
        RECEIPT["oracle_sha256"] = hashlib.sha256((ROOT / "tests/fixtures/expected.json").read_bytes()).hexdigest()
        Path(sys.argv[4]).write_text(json.dumps(RECEIPT, indent=2) + "\n")
