"""SYS11 provider qualification, ranking and recovery through the installed CLI."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BIN = Path(sys.argv[1]).resolve()
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def call(*args, error=None, cli=BIN):
    result = subprocess.run([cli, *args], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == (2 if error else 0), (args, result.stderr[:500])
    if error:
        assert error in result.stderr, result.stderr
    return result.stdout


def read(path):
    return json.loads(path.read_bytes())


with TemporaryDirectory() as folder:
    root = Path(folder)
    recipe = root / "test.yaml"
    original = (EXAMPLES / "life.yaml").read_text()
    for name, op in [
        ("life", "lattice.life.count.v1"),
        ("gray-scott", "field.gray_scott.step.v1"),
        ("hypergraph", "swap_middle"),
        ("growth", "double_live"),
    ]:
        plan = json.loads(call("plan", EXAMPLES / (name + ".yaml")))
        assert op in plan["placement"]["required_operations"]
        assert plan["placement"]["backend"] == "cpu"

    invalid = root / "refused"
    for extra, error in [
        ("required_operations: [readback, missing.step]", "missing operation missing.step"),
        ("alternatives: [cuda]", "require forbids alternatives"),
        ("alternatives: [unknown]", "expected one of"),
    ]:
        recipe.write_text(original.replace("placement: require", "placement: require\n  " + extra))
        call("run", recipe, invalid, error=error)
        assert not invalid.exists()

    cli = root / "biosphere"
    worker = root / "biosphere-life"
    shutil.copy2(BIN, cli)
    shutil.copy2(BIN.parent / worker.name, worker)
    preferred = original.replace("backend: cpu", "backend: cuda").replace(
        "placement: require", "placement: prefer\n  alternatives: [cpu]"
    )
    recipe.write_text(preferred)
    receipt = json.loads(call("plan", recipe, cli=cli))["placement"]
    assert receipt["backend"] == "cpu" and "unavailable" in receipt["candidates"][0]["rejection"]
    recipe.write_text(preferred.replace("prefer", "auto"))
    pin = json.loads(call("plan", recipe, cli=cli))["placement"]
    assert pin["backend"] == "cpu" and pin["candidates"][1]["probe_ns"] > 0
    out = root / "campaign"
    call("run", recipe, out, "--placement-lock", json.dumps(pin), cli=cli)
    lock = out / "study.lock.json"
    assert read(lock)["placement"] == pin
    for job in out.glob("runs/*/attempts/1/input.json"):
        assert read(job)["placement_sha256"] == pin["sha256"]
        assert read(job)["device"] == pin["device"]
    report = read(out / "reports/summary.json")
    assert report["backend"] == "cpu" and report["placement"] == pin
    call("restore", out, "12", root / "child", cli=cli)
    assert read(root / "child/study.lock.json")["placement"] == pin

    # Synthetic capability and timing data exercise planning only.
    mock = root / "biosphere-life-cuda"
    data = dict(pin["candidates"][1], backend="cuda", device="test probe", probe_ns=1)
    mock.write_text("#!/bin/sh\necho '" + json.dumps(data) + "'\n")
    mock.chmod(0o755)
    complete = mock.read_text()
    data["operations"] = list(data["operations"])
    data["operations"].remove("lattice.life.count.v1")
    mock.write_text("#!/bin/sh\necho '" + json.dumps(data) + "'\n")
    recipe.write_text(original.replace("backend: cpu", "backend: cuda"))
    call("run", recipe, invalid, cli=cli, error="missing operation lattice.life.count.v1")
    assert not invalid.exists()
    recipe.write_text(preferred.replace("prefer", "auto"))
    mock.write_text(complete)
    ranked = json.loads(call("plan", recipe, cli=cli))["placement"]
    assert ranked["backend"] == "cuda" and len(ranked["candidates"]) == 2
    call("resume", out, cli=cli)
    assert read(lock)["placement"] == pin
    worker.unlink()
    call("resume", out, error="worker unavailable", cli=cli)
    call("reindex", out, cli=cli)
    changed = read(lock)
    changed["placement"]["reason"] = "edited"
    lock.write_text(json.dumps(changed))
    call("reindex", out, error="invalid placement receipt", cli=cli)

    # Old strict campaigns predate placement receipts and must still reindex.
    legacy = root / "legacy"
    call("run", EXAMPLES / "life.yaml", legacy)
    for file in [legacy / "study.lock.json", *legacy.glob("runs/*/attempts/1/input.json")]:
        obj = read(file)
        for key in ("placement", "placement_sha256", "device", "sample_protocol", "segment_protocol"):
            obj.pop(key, None)
        file.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n")
        if file.name == "input.json":
            for marker in (file.parent / "output").glob("*.manifest.json"):
                entry = read(marker)
                del entry["samples"], entry["sample_sha256"]
                entry["job_sha256"] = hashlib.sha256(file.read_bytes().rstrip()).hexdigest()
                marker.write_text(json.dumps(entry, sort_keys=True, separators=(",", ":")) + "\n")
    call("reindex", legacy)
    call("resume", legacy)

    recipe.write_text(original.replace("placement: require", "placement: auto"))
    project = root / "lab"
    manifest = root / "manifest.json"
    doc = read(EXAMPLES / "project.json")
    doc["tasks"] = [{"id": "life", "kind": "study", "recipe": recipe.name}]
    manifest.write_text(json.dumps(doc))
    call("project", "create", project)
    call("project", "submit", project, manifest)
    call("project", "submit", project, manifest)
    call("project", "run", project)
    task = json.loads(call("project", "inspect", project, "mixed/life"))
    assert task["state"] == "completed"
    assert task["attempts"][0]["report"]["placement"]["policy"] == "auto"

    if len(sys.argv) == 3:
        accelerator = sys.argv[2]
        for name in ("life", "gray-scott", "hypergraph"):
            source = (EXAMPLES / (name + ".yaml")).read_text()
            recipe.write_text(
                source.replace(
                    "placement: require", f"placement: auto\n  alternatives: [{accelerator}]"
                )
            )
            receipt = json.loads(call("plan", recipe))["placement"]
            cpu, device = receipt["candidates"]
            assert device["backend"] == accelerator and device["transfers"]
            assert cpu["backend"] == "cpu" and not cpu["transfers"]
            best = min((cpu, device), key=lambda candidate: candidate["probe_ns"])
            assert receipt["backend"] == best["backend"]
            print(name, accelerator, device["device"], "selected", best["backend"])
            destination = root / name
            call("run", recipe, destination, "--placement-lock", json.dumps(receipt))
            assert read(destination / "reports/summary.json")["placement"] == receipt
