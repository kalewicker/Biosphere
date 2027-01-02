"""Exercise the real grid writers on both sides of data and manifest publication."""

import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI, WRITER = (Path(p).resolve() for p in sys.argv[1:3])
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def invoke(*args, code=0, phase=None, step=0):
    proc = subprocess.run(
        [fault_cli if phase else CLI, *map(str, args)],
        env=dict(os.environ, E03_PHASE=phase or "", E03_STEP=str(step)),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == code, (args, proc.stderr, proc.stdout[-500:])
    return proc.stdout if code != 2 else proc.stderr


def summary(path):
    return json.loads((path / "reports/summary.json").read_bytes())


def outputs(path):
    return {a["run_id"]: path / a["path"] / "output" for a in summary(path)["attempts"]}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_child(parent, child, expected, reference, ext, stop):
    report = summary(child)
    lineage = report["restore"]
    assert lineage["selection"] == "latest" and lineage["tick"] == expected
    assert lineage["parent"] == summary(parent)["campaign_id"]
    assert lineage["parent_binary_sha256"] == summary(parent)["placement"]["binary_sha256"]
    assert report["placement"]["binary_sha256"] == sha(CLI.with_name("biosphere-" + ext))
    assert report["completed"] == len(reference) == len(lineage["sources"])
    for run, output in outputs(child).items():
        src = outputs(parent)[run]
        ref = lineage["sources"][run]
        assert ref["manifest_sha256"] == sha(src / f"{expected}.manifest.json")
        assert (
            ref["attempt_id"] == json.loads((src.parent / "input.json").read_bytes())["attempt_id"]
        )
        assert sha(output.parent / ("restore." + ext)) == ref["sha256"] == lineage["hashes"][run]
        assert sha(output / f"{stop}.{ext}") == sha(reference[run] / f"{stop}.{ext}")


def exercise(tmp, recipe, ext, period, stop):
    clean = tmp / "clean"
    invoke("run", recipe, clean)
    ref = outputs(clean)
    # Force the bounded scan fallback with unrelated files and malformed names.
    original = summary(clean)
    for output in ref.values():
        for i in range(2 * (stop + 1) + 18):
            (output / f"unrelated-{i}").touch()
        for name in ("999999999999999", "-1", "01", "1x", ""):
            (output / f"{name}.manifest.json").write_text("{}")
    invoke("reindex", clean)
    assert summary(clean) == original
    target = 2 * period
    for phase in ("staged", "data", "before", "after", "pressure"):
        root = tmp / phase
        invoke("run", recipe, root, code=1, phase=phase, step=target)
        doc = summary(root)
        assert doc["failed"] == len(ref) and not doc["completed"]
        assert all(
            a["code"] == (73 if phase == "pressure" else signal.SIGKILL) and not a["selected"]
            for a in doc["attempts"]
        )
        expected = target if phase == "after" else period
        for out in outputs(root).values():
            assert (out / f"{target}.{ext}.tmp").exists() == (phase == "staged")
            assert (out / f"{target}.{ext}").exists() == (phase != "staged")
            assert (out / f"{target}.manifest.json").exists() == (phase == "after")
            assert not (out / "result.json").exists()
            if phase == "pressure":
                assert (out / f"{target}.manifest.json.tmp").stat().st_size <= 32
        original = {f: sha(f) for f in (root / "runs").rglob("*") if f.is_file()}
        child = tmp / (phase + "-resume")
        invoke("restore", root, "latest", child)
        check_child(root, child, expected, ref, ext, stop)
        invoke("reindex", root, code=1)
        with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
            assert db.execute("SELECT count(*),max(batch) FROM checkpoints").fetchone() == (
                len(ref) * (expected // period + 1),
                expected,
            )
        assert summary(root) == doc
        assert original == {f: sha(f) for f in (root / "runs").rglob("*") if f.is_file()}
    # Exercise format validation independently of the digest on a failed
    # run without terminal evidence. Keep the original interruption intact.
    invalid = tmp / "invalid-state"
    shutil.copytree(tmp / "after", invalid)
    bad = next(iter(outputs(invalid).values()))
    frame = bad / f"{target}.{ext}"
    marker = bad / f"{target}.manifest.json"
    state = bytearray(frame.read_bytes())
    if ext == "life":
        state[-1] = 2
    else:
        state[-4:] = bytes.fromhex("0000c07f")  # quiet NaN
    frame.write_bytes(state)
    entry = json.loads(marker.read_bytes())
    entry["sha256"] = sha(frame)
    marker.write_text(json.dumps(entry, separators=(",", ":"), sort_keys=True) + "\n")
    child = tmp / "decoded"
    invoke("restore", invalid, "latest", child)
    check_child(invalid, child, period, ref, ext, stop)
    # Only one treatment loses the final generation. A paired study must
    # roll back to the same boundary for every member.
    damaged = tmp / "damaged"
    shutil.copytree(clean, damaged)
    out = next(iter(outputs(damaged).values()))
    marker = out / f"{stop}.manifest.json"
    raw = marker.read_bytes()
    data = out / f"{stop}.{ext}"
    original = data.read_bytes()
    for fault in ("truncated", "foreign", "payload"):
        marker.write_bytes(raw)
        data.write_bytes(original)
        if fault == "truncated":
            marker.write_bytes(raw[:-3])
        elif fault == "foreign":
            shutil.copyfile(
                next(iter(outputs(tmp / "after-resume").values())) / marker.name, marker
            )
        else:
            data.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        invoke("restore", damaged, stop, tmp / "exact", code=2)
        assert not (tmp / "exact").exists()
        invoke("reindex", damaged, code=2)
        child = tmp / fault
        invoke("restore", damaged, "latest", child)
        check_child(damaged, child, stop - period, ref, ext, stop)
    for path in out.glob("*.manifest.json"):
        path.unlink()
    assert "no valid committed" in invoke("restore", damaged, "latest", tmp / "none", code=2)
    assert not (tmp / "none").exists()
    if ext == "life":
        invoke("fork", damaged, EXAMPLES / "life-fork.json", tmp / "bad-fork", code=2)
    # Reusing a worker directory must never overwrite committed evidence.
    out = next(iter(ref.values()))
    frozen = {f: sha(f) for f in out.iterdir()}
    worker = CLI.with_name("biosphere-" + ext)
    assert (
        subprocess.run(
            [worker, out.parent / "input.json", out], capture_output=True, check=False
        ).returncode
        == 1
    )
    assert frozen == {f: sha(f) for f in out.iterdir()}


def rolling(tmp):
    recipe = tmp / "rolling.yaml"
    recipe.write_text(
        (EXAMPLES / "life.yaml")
        .read_text()
        .replace("[initial, latest, pinned]", "[latest]")
        .replace("every: 4", "every: 8")
    )
    root = tmp / "rolling"
    invoke("run", recipe, root, phase="pressure", step=24, code=1)
    for out in outputs(root).values():
        assert (out / "0.life").is_file() and not (out / "0.manifest.json").exists()
        assert (out / "12.manifest.json").is_file() and (out / "12.life").is_file()
    child = tmp / "rolling-child"
    invoke("restore", root, "latest", child)
    assert summary(child)["restore"]["tick"] == 12
    for out in outputs(child).values():
        assert not (out / "12.life").exists()
        assert [p.name for p in out.glob("*.manifest.json")] == ["48.manifest.json"]


def long_life(tmp):
    recipe = tmp / "long.yaml"
    doc = json.loads(invoke("plan", EXAMPLES / "life.yaml"))["recipe"]
    doc["execution"]["stop"]["at"] = doc["analysis"]["endpoints"][0]["at"] = 4096
    doc["record"]["observations"][1]["every"] = 4096
    doc["record"].update(checkpoint_every=1024, pinned_ticks=[3072])
    recipe.write_text(json.dumps(doc))
    storage = json.loads(invoke("plan", recipe))["storage"]
    assert storage["retained_checkpoints"] == [0, 3072, 4096]
    assert storage["manifest_bytes_upper_bound"] == 8 * (4096 + 9 * 4096)
    clean = tmp / "long-clean"
    invoke("run", recipe, clean)
    ref = outputs(clean)
    for out in ref.values():
        assert (out / "3072.manifest.json").stat().st_size > 4096
        assert not (out / "2048.manifest.json").exists()
    rows = json.loads(invoke("query", clean, 3071, 4096))["rows"]
    assert len(rows) == 2 * 1026 and all(r["valid"] for r in rows)
    invoke("reindex", clean)
    assert json.loads(invoke("query", clean, 3071, 4096))["rows"] == rows

    # A torn final manifest must leave the pinned prefix usable by both arms.
    broken = tmp / "long-broken"
    invoke("run", recipe, broken, code=1, phase="pressure", step=4096)
    child = tmp / "long-child"
    invoke("restore", broken, "latest", child)
    check_child(broken, child, 3072, ref, "life", 4096)
    for stream in summary(child)["sample_streams"]:
        assert stream["inherited"] == 3072 and len(stream["values"]) == 4097

    def values(root):
        return sorted(
            (r["run_id"], r["step"], r["value"])
            for r in json.loads(invoke("query", root, 0, 4096))["rows"]
        )

    assert values(child) == values(clean)

    # Independent tick, sample, work, write count and serialized volume bounds.
    for key in ("ticks", "samples", "work", "frames", "volume"):
        bad = json.loads(json.dumps(doc))
        if key == "ticks":
            bad["execution"]["stop"]["at"] = bad["analysis"]["endpoints"][0]["at"] = 4097
        elif key == "samples":
            bad["replication"]["seeds"] = [1, 2, 3]
        elif key == "work":
            bad["model"]["parameters"].update(width=512, height=512)
        elif key == "frames":
            bad["record"]["checkpoint_every"] = 8
        else:
            bad["record"]["checkpoint_every"] = 16
            bad["model"]["parameters"].update(width=511, height=512)
        recipe.write_text(json.dumps(bad))
        assert "work budget exceeded" in invoke("plan", recipe, code=2)


def long_field(tmp, backend):
    recipe = tmp / "long-field.yaml"
    doc = json.loads(invoke("plan", EXAMPLES / "gray-scott.yaml"))["recipe"]
    doc["execution"]["backend"] = backend
    if backend == "metal":
        # Two 256-square buffers fill exactly 1 MiB before the validation word.
        bounded = json.loads(json.dumps(doc))
        bounded["model"]["parameters"].update(width=256, height=256)
        bounded["execution"]["budget_per_run"]["device_mib"] = 1
        recipe.write_text(json.dumps(bounded))
        assert "device buffer budget exceeded" in invoke("plan", recipe, code=2)
    doc["model"]["initial"]["cells"][0]["v"] = 1e20
    recipe.write_text(json.dumps(doc))
    overflow = tmp / "overflow"
    invoke("run", recipe, overflow, code=1)
    (out,) = outputs(overflow).values()
    assert (
        "nonfinite field at step 1 x=4 y=3 channel=u"
        in (out.parent / "logs/stderr.log").read_text()
    )

    # This 9x7 grid ends in a partial vector. Multiple overflows must
    # report the earliest row-major site regardless of recipe order.
    cells = doc["model"]["initial"]["cells"]
    for name, locations, x, y in (
        ("tail", [(8, 6)], 8, 6),
        ("multiple", [(8, 6), (0, 3), (7, 1)], 7, 1),
    ):
        doc["model"]["initial"]["cells"] = [dict(cells[0], x=i, y=j) for i, j in locations]
        recipe.write_text(json.dumps(doc))
        invoke("run", recipe, tmp / name, code=1)
        (out,) = outputs(tmp / name).values()
        error = (out.parent / "logs/stderr.log").read_text()
        assert f"nonfinite field at step 1 x={x} y={y} channel=u" in error
        assert not (out / "1.field").exists() and not (out / "result.json").exists()
    doc["model"]["initial"]["cells"] = cells

    # Slowly varying numbers keep both center channels long enough to exercise
    # the old 144 KiB catalog limit even on a small grid.
    doc["model"]["parameters"].update(diffusion_u=0, diffusion_v=0, feed=0.00001, kill=0.0001)
    doc["model"]["initial"]["cells"][0].update(u=0.637, v=0.001)
    doc["execution"]["stop"]["at"] = 4096
    doc["record"].update(checkpoint_every=4000, snapshot_every=4096)
    recipe.write_text(json.dumps(doc))
    storage = json.loads(invoke("plan", recipe))["storage"]
    assert storage["manifest_bytes_upper_bound"] == 3 * (1024 + 56 * 4097)
    clean = tmp / "field-clean"
    invoke("run", recipe, clean)
    ref = outputs(clean)
    (out,) = ref.values()
    assert (out / "4000.manifest.json").stat().st_size > 4096 + 35 * 4096
    assert (out / "evidence.json").stat().st_size > 65536
    assert summary(clean)["field"][0]["backend"] == backend
    if backend == "metal":
        placement = summary(clean)["field"][0]["placement"]
        assert placement["validation"] == "metal.first_invalid_word.v1"
        assert placement["validated_steps"] == 4096
        assert placement["buffer_bytes"] == 9 * 7 * 16 + 4
        evidence = out / "evidence.json"
        outcome = out.parent / "outcome.json"
        raw, saved = evidence.read_bytes(), outcome.read_bytes()
        changed = json.loads(raw)
        changed["placement"]["validated_steps"] -= 1
        evidence.write_text(json.dumps(changed))
        outcome.write_text(json.dumps(dict(json.loads(saved), evidence_sha256=sha(evidence))))
        assert "inconsistent device validation" in invoke("reindex", clean, code=2)
        evidence.write_bytes(raw)
        outcome.write_bytes(saved)
        invoke("reindex", clean)

    def values(root):
        rows = json.loads(invoke("query", root, 0, 4096))["rows"]
        assert len(rows) == 8194 and all(r["valid"] for r in rows)
        return sorted((r["series"], r["step"], r["value"]) for r in rows)

    sys.path.insert(0, str(EXAMPLES.parent))
    from science.measurements.campaign import observe

    (observations,) = observe(clean)
    assert [s["time"] for s in observations["samples"]] == [0, 4096]
    assert all("state" in s for s in observations["samples"])
    expected = values(clean)
    invoke("reindex", clean)
    assert values(clean) == expected
    child = tmp / "field-child"
    if backend == "cpu":
        broken = tmp / "field-broken"
        invoke("run", recipe, broken, code=1, phase="pressure", step=4096)
        invoke("restore", broken, "latest", child)
        check_child(broken, child, 4000, ref, "field", 4096)
    else:
        invoke("restore", clean, 4000, child)
        (resumed,) = outputs(child).values()
        assert sha(resumed / "4096.field") == sha(out / "4096.field")
    assert summary(child)["sample_streams"][0]["inherited"] == 4000
    assert values(child) == expected

    for key in ("work", "frames", "volume", "ticks"):
        bad = json.loads(json.dumps(doc))
        if key == "ticks":
            bad["execution"]["stop"]["at"] = 4097
        elif key == "work":
            bad["model"]["parameters"].update(width=512, height=256)
        elif key == "frames":
            bad["record"].update(snapshot_every=16, checkpoint_every=17)
        else:
            bad["model"]["parameters"].update(width=511, height=256)
            bad["record"].update(snapshot_every=16, checkpoint_every=16)
        recipe.write_text(json.dumps(bad))
        error = invoke("plan", recipe, code=2)
        assert key == "ticks" or "work budget exceeded" in error


def project(tmp):
    manifest = tmp / "queue.json"
    root = tmp / "project"
    doc = json.loads((EXAMPLES / "project.json").read_bytes())
    doc["tasks"] = [
        {"id": "parent", "kind": "study", "recipe": str(EXAMPLES / "life.yaml")},
        {"id": "resume", "kind": "restore", "source": "parent", "step": "latest"},
        {"id": "blocked", "kind": "restore", "source": "parent", "step": 12},
    ]
    manifest.write_text(json.dumps(doc))
    invoke("project", "submit", root, manifest, phase="clean")
    invoke("project", "run", root, "--limit", 1, phase="before", step=24, code=1)
    invoke("project", "resume", root, phase="clean", code=1)
    rows = summary(root)["tasks"]
    assert [rows["mixed/" + key]["state"] for key in ("parent", "resume", "blocked")] == [
        "failed",
        "completed",
        "blocked",
    ]
    assert rows["mixed/parent"]["attempts"][0]["latest_common_step"] == 12
    assert rows["mixed/resume"]["attempts"][0]["restore"]["tick"] == 12
    invoke("project", "reindex", root, phase="clean")
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute(
            "SELECT count(*) FROM checkpoints WHERE attempt=?",
            (rows["mixed/parent"]["attempts"][0]["id"],),
        ).fetchone() == (4,)


if not __debug__:
    raise RuntimeError("assertions required")
with TemporaryDirectory() as folder:
    base = Path(folder)
    if len(sys.argv) == 4:
        long_field(base, sys.argv[3])
        sys.exit(0)
    fault_cli = base / "biosphere"
    shutil.copy2(CLI, fault_cli)
    shutil.copytree(CLI.parent / "project-runtime", base / "project-runtime")
    for ext, recipe, period, stop in (
        ("life", "life.yaml", 12, 48),
        ("field", "gray-scott.yaml", 4, 16),
    ):
        shutil.copy2(WRITER, base / ("biosphere-" + ext))
        exercise(base / ext, EXAMPLES / recipe, ext, period, stop)
    long_life(base)
    long_field(base, "cpu")
    rolling(base)
    project(base)
