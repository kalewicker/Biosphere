"""BS-009. Independent snapshot reader and full-trajectory oracle comparison."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

CLI, WORKER = map(Path, sys.argv[1:])
ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "examples/life.yaml"
ORACLE = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())


def call(*args, error=None, executable=CLI):
    proc = subprocess.run([executable, *args], capture_output=True, text=True, timeout=10)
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
    assert summary["comparison"] == {"first_count_difference": 25,
                                     "first_frame_difference": 28 if interval == 4 else 25}
    assert [row["value"] for row in summary["runs"]] == [5, 4]
    for row, trace in zip(summary["runs"], summary["life"], strict=True):
        name = row["treatment"]
        reference = ORACLE[name]
        assert trace["backend"] == "cpu" and trace["dispatches"] == 48 - start
        assert trace["counts"] == list(map(len, reference[start:]))
        assert trace["frames"] == list(range(start, 49, interval))
        assert trace["checkpoints"] == list(range(start, 49, 12))
        for tick in trace["frames"]:
            actual = (output(root, row) / f"{tick}.life").read_bytes()
            assert actual == encode(tick, int(name == "torus"), reference[tick]), (name, tick)
            assert hashlib.sha256(actual).hexdigest() == trace["sha256"][str(tick)]


def replay(tmp, interval):
    source, child = tmp / f"full{interval}", tmp / f"child{interval}"
    recipe = tmp / f"study{interval}.yaml"
    recipe.write_text(RECIPE.read_text().replace("every: 4", f"every: {interval}"))
    call("run", recipe, source)
    trajectory(source, 0, interval)
    call("restore", source, "12", child)
    trajectory(child, 12, interval)
    assert read(child)["restore"]["parent"] == read(source)["campaign_id"]
    for before, after in zip(read(source)["runs"], read(child)["runs"], strict=True):
        for f in output(child, after).glob("*.life"):
            assert f.read_bytes() == (output(source, before) / f.name).read_bytes()
    call("restore", source, "4", tmp / "bad", error="no checkpoint")
    path = output(source, read(source)["runs"][0]) / "12.life"
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([1 - raw[-1]]))
    call("restore", source, "12", tmp / "bad", error="digest mismatch")
    assert not (tmp / "bad").exists()
    call("report", source, error="corrupt Life snapshot")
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
        call(tmp / "input.json", tmp / "out", executable=WORKER)
        for t, cells in enumerate([initial, middle, initial], 12):
            assert (tmp / "out" / f"{t}.life").read_bytes() == encode(t, 0, cells)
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
