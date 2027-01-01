"""Gray–Scott F1/F2. Decode canonical frames independently of the C++ code."""
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile

CLI, WORKER = map(Path, sys.argv[1:3])
BACKEND, RECEIPT = sys.argv[3:]
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures"
ORACLE = json.loads((FIXTURES / "expected.json").read_text())["field"]
BOUNDS = json.loads((FIXTURES / "field_bounds.json").read_text())
RECIPE = (ROOT / "examples/gray-scott.yaml").read_text().replace("backend: cpu", f"backend: {BACKEND}")


def call(*args, code=0, exe=CLI):
    p = subprocess.run([exe, *map(str, args)], capture_output=True, text=True, timeout=45)
    assert p.returncode == code, (p.returncode, p.stdout, p.stderr)
    return p.stderr


def summary(root):
    return json.loads((root / "reports/summary.json").read_bytes())


def output(root):
    return root / summary(root)["attempts"][0]["path"] / "output"


def run(tmp, name, text=RECIPE, code=0):
    recipe = tmp / f"{name}.yaml"
    recipe.write_text(text)
    root = tmp / name
    call("run", recipe, root, code=code)
    return root


def frame(path, step):
    raw = (path / f"{step}.field").read_bytes()
    assert struct.unpack("<8sIII", raw[:20]) == (b"BSGRAY01", 9, 7, step)
    assert raw[20:36] == struct.pack("<ffff", .16, .08, .035, .065)
    cells = list(struct.iter_unpack("<ff", raw[36:]))
    assert len(cells) == 63 and all(math.isfinite(x) for pair in cells for x in pair)
    return cells


def compare(path, step):
    cells = frame(path, step)
    errors = []
    for i, (actual, expected) in enumerate(zip(cells, ORACLE[str(step)], strict=True)):
        for channel, (x, ref) in enumerate(zip(actual, expected, strict=True)):
            assert math.isfinite(ref)
            diff = abs(x-ref)
            bound = BOUNDS["absolute"] + BOUNDS["relative"] * abs(ref)
            site = [i % 9, i // 9, "uv"[channel]]
            assert diff <= bound, (step, site, x, ref, diff, bound)
            errors.append((diff, diff/abs(ref) if ref else None, diff/bound, site))
    assert len(errors) == BOUNDS["values_per_step"]
    worst = max(errors, key=lambda e: e[0])
    return dict(step=step, values=len(errors), max_abs=worst[0], max_abs_site=worst[3],
                max_relative_nonzero=max(e[1] for e in errors if e[1] is not None),
                max_bound_fraction=max(e[2] for e in errors), nonfinite=0, first_violation=None)


def cross_check(tmp, gpu):
    """Compare trajectories and import a foreign checkpoint in each worker directly."""
    cpu = output(run(tmp, "cpu", RECIPE.replace(f"backend: {BACKEND}", "backend: cpu")))
    differences = []
    for step in range(17):
        pairs = zip(frame(cpu, step), frame(gpu, step), strict=True)
        errors = [abs(a-b) for left, right in pairs for a, b in zip(left, right)]
        differences.append(dict(step=step, differing_values=sum(e != 0 for e in errors),
                                max_absolute=max(errors)))
    imports = []
    for source, destination, worker, backend in [
            (cpu, gpu, WORKER, BACKEND), (gpu, cpu, CLI.with_name("biosphere-field"), "cpu")]:
        folder = tmp / f"import-{backend}"
        folder.mkdir()
        snapshot = (source / "4.field").read_bytes()
        (folder / "restore.field").write_bytes(snapshot)
        job = json.loads((destination.parent / "input.json").read_bytes())
        job["restore"] = dict(tick=4, sha256=hashlib.sha256(snapshot).hexdigest())
        (folder / "input.json").write_text(json.dumps(job))
        call(folder / "input.json", folder / "out", exe=worker)
        assert (folder / "out/4.field").read_bytes() == snapshot
        trace = json.loads((folder / "out/evidence.json").read_bytes())
        assert trace["backend"] == backend and trace["dispatches"] == 12
        imports.append(dict(destination=backend, step_4_exact=True,
                            final=compare(folder / "out", 16)))
    return dict(cpu_differences=differences, worker_imports=imports)


def f1(tmp):
    full = run(tmp, "full")
    state = summary(full)
    trace, = state["field"]
    assert state["completed"] == 1 and trace["backend"] == BACKEND
    assert trace["placement"]["completed_steps"] == trace["dispatches"] == 16
    assert trace["precision"] == "fp32" and trace["placement"]["policy"] == "require"
    assert trace["checkpoints"] == [0, 4, 8, 12, 16] and trace["frames"] == list(range(17))
    path = output(full)
    assert [list(cell) for cell in frame(path, 0)] == ORACLE["0"]
    measurements = [compare(path, step) for step in BOUNDS["steps"]]
    for step in range(17):
        assert list(frame(path, step)[31]) == trace["centers"][step]
    assert state["runs"][0]["value"] == trace["centers"][-1][1]
    call("reindex", full)
    assert summary(full) == state
    with closing(sqlite3.connect(full / "catalog.sqlite")) as db:
        assert db.execute("select value from attempts where selected").fetchone()[0] == state["runs"][0]["value"]
    restored = tmp / "restored"
    call("restore", full, 4, restored)
    suffix = summary(restored)["field"][0]
    assert suffix["start"] == 4 and suffix["dispatches"] == 12
    assert suffix["centers"] == trace["centers"][4:]
    after = output(restored)
    for step in range(4, 17):
        file = f"{step}.field"
        assert (path / file).read_bytes() == (after / file).read_bytes()
    call("restore", full, 1, tmp / "not-checkpoint", code=2)
    cross = cross_check(tmp, path) if BACKEND != "cpu" else {}
    bad = path / "4.field"
    original = bad.read_bytes()
    bad.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    assert "digest mismatch" in call("restore", full, 4, tmp / "damaged", code=2)
    assert "corrupt field snapshot" in call("report", full, code=2)
    (path / "16.manifest.json").unlink()
    fallback = tmp / "fallback"
    call("restore", full, "latest", fallback)
    assert summary(fallback)["restore"]["tick"] == 12
    assert summary(fallback)["field"][0]["centers"] == trace["centers"][12:]
    assert (output(fallback) / "16.field").read_bytes() == (path / "16.field").read_bytes()
    job = json.loads((after.parent / "input.json").read_bytes())
    for invalid in [original[:-1], original[:20] + bytes(16) + original[36:],
                    original[:36] + struct.pack("<f", math.nan) + original[40:]]:
        (tmp / "restore.field").write_bytes(invalid)
        job["restore"]["sha256"] = hashlib.sha256(invalid).hexdigest()
        (tmp / "input.json").write_text(json.dumps(job))
        assert "snapshot" in call(tmp / "input.json", tmp / "invalid", exe=WORKER, code=1)
    return dict(backend=BACKEND, placement=trace["placement"], measurements=measurements,
                worker_sha256=state["attempts"][0]["binary_sha256"], bounds=BOUNDS,
                oracle_sha256=hashlib.sha256((FIXTURES / "expected.json").read_bytes()).hexdigest(),
                final_sha256=trace["sha256"]["16"], restored_frames_exact=13, **cross)


def f2(tmp):
    cell = "{x: 4, y: 3, u: 0.5, v: 0.25}"
    equilibrium = output(run(tmp, "equilibrium", RECIPE.replace(cell, "{x: 4, y: 3, u: 1, v: 0}")))
    for step in range(17):
        assert frame(equilibrium, step) == [(1., 0.)]*63
    edge = output(run(tmp, "edge", RECIPE.replace("x: 4, y: 3", "x: 0, y: 0")))
    for step in (1, 16):
        shifted = frame(edge, step)
        for i, ref in enumerate(ORACLE[str(step)]):
            x, y = (i % 9 - 4) % 9, (i // 9 - 3) % 7
            for a, b in zip(shifted[y*9+x], ref):
                assert abs(a-b) <= BOUNDS["absolute"] + BOUNDS["relative"]*abs(b)
    custom = RECIPE.replace("0.035", "0.05").replace("0.065", "0.025").replace("0.16", "0.125").replace("0.08", "0.04")
    varied = run(tmp, "custom", custom.replace("at: 16", "at: 1"))
    u, v = summary(varied)["field"][0]["centers"][1]
    assert abs(u - (.5 + .125*2 - .03125 + .025)) < 2e-6
    assert abs(v - (.25 - .04 + .03125 - .075*.25)) < 2e-6
    negative = run(tmp, "unclipped", RECIPE.replace("v: 0.25", "v: 2").replace("at: 16", "at: 1"))
    assert frame(output(negative), 1)[31][0] < 0
    failure = run(tmp, "overflow", RECIPE.replace("v: 0.25", "v: 1e20"), code=1)
    state = summary(failure)
    assert state["failed"] == 1 and state["attempts"][0]["reason"] == "numerical_failure"
    assert "value" not in state["runs"][0] and not (output(failure) / "1.field").exists()
    assert "step 1" in (output(failure).parent / "logs/stderr.log").read_text()
    for old, new in [("dt: 1", "dt: 9"), ("u: 0.5", "u: -1"), ("v: 0.25", "v: .nan"),
                     ("x: 4", "x: 9"), ("feed: 0.035", "feed: -0.1"), ("diffusion_u: 0.16", "diffusion_u: 0.26")]:
        bad = tmp / "invalid.yaml"
        bad.write_text(RECIPE.replace(old, new))
        call("validate", bad, code=2)
    if BACKEND == "cpu":
        oversized = RECIPE.replace("width: 9", "width: 4096").replace("height: 7", "height: 4096")
        assert not run(tmp, "budget", oversized, code=2).exists()
        assert not run(tmp, "unavailable", RECIPE.replace("backend: cpu", "backend: cuda")
                       .replace("width: 9", "width: 4096").replace("height: 7", "height: 20")
                       .replace("device_mib: 64", "device_mib: 1"), code=2).exists()


if not __debug__:
    raise RuntimeError("tests require assertions enabled")
with tempfile.TemporaryDirectory() as directory:
    workspace = Path(directory)
    receipt = f1(workspace)
    f2(workspace)
    receipt.update(f1="passed", f2="passed")
    Path(RECEIPT).write_text(json.dumps(receipt, indent=2) + "\n")
