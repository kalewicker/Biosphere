"""Exercise the installed threaded CPU route against the scalar workers."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
EX = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0):
    result = subprocess.run([CLI, *args], capture_output=True, timeout=45, check=False)
    assert result.returncode == code, (args, result.returncode, result.stderr)
    return result.stderr if code else result.stdout


def read(path):
    return json.loads(path.read_bytes())


def report(root):
    return read(root / "reports/summary.json")


def check(root, engine, count, reference, tick):
    doc = report(root)
    assert doc["completed"] == len(reference[engine]) == len(doc[engine])
    assert doc["placement"]["cpu_threads"] == count
    assert doc["placement"]["candidates"][0]["cpu_threads"] == count
    series = "counts" if engine == "life" else "centers"
    for trace, original in zip(doc[engine], reference[engine], strict=True):
        assert trace["start"] == tick and trace[series] == original[series][tick:]
        assert trace["placement"]["cpu_threads"] == count
        if engine == "life":
            assert trace["placement"]["architecture"] == ("scalar" if count == 1 else "threaded")
        assert trace["sha256"] == {k: v for k, v in original["sha256"].items() if int(k) >= tick}
    for run in doc["runs"]:
        attempt = root / run["source"]
        assert read(attempt / "input.json")["cpu_threads"] == count
    assert [s["values"] for s in doc["sample_streams"]] == [
        s["values"] for s in reference["sample_streams"]
    ]
    call("reindex", root)
    assert doc == report(root)


with TemporaryDirectory() as tmp:
    base = Path(tmp)
    recipe = base / "recipe.yaml"
    for engine, name, tick, height in (("life", "life", 12, 9), ("field", "gray-scott", 4, 7)):
        original = (EX / f"{name}.yaml").read_text()
        baseline = base / engine
        call("run", EX / f"{name}.yaml", baseline)
        reference = report(baseline)
        assert "cpu_threads" not in reference["placement"]
        source = original.replace("backend: cpu", "backend: cpu\n  cpu_threads: THREADS")
        for invalid in ("0", "-1", "true", "1.5", str(height + 1), "33"):
            recipe.write_text(source.replace("THREADS", invalid))
            call("validate", recipe, code=2)
        for old, new in (
            ("backend: cpu", "backend: metal"),
            ("placement: require", "placement: auto"),
        ):
            recipe.write_text(source.replace("THREADS", "2").replace(old, new))
            call("validate", recipe, code=2)
        for count in (1, 2, 4, height):
            recipe.write_text(source.replace("THREADS", str(count)))
            pin = json.loads(call("plan", recipe))["placement"]
            assert pin["cpu_threads"] == count
            root = base / f"{engine}-{count}"
            child = base / f"{engine}-{count}-restored"
            call("run", recipe, root, "--placement-lock", json.dumps(pin))
            check(root, engine, count, reference, 0)
            call("restore", root, str(tick), child)
            check(child, engine, count, reference, tick)

        # Exercise the maximum team with uneven row ranges and a working
        # set that spans many cache lines. Reuse both buffers across steps.
        large = json.loads(call("plan", EX / f"{name}.yaml"))["recipe"]
        large["model"]["parameters"].update(width=257, height=65)
        if engine == "field":
            large["model"]["initial"]["cells"][0].update(x=128, y=32)
        serial = base / f"{engine}-large"
        threaded = base / f"{engine}-large-32"
        recipe.write_text(json.dumps(large))
        call("run", recipe, serial)
        large["execution"]["cpu_threads"] = 32
        recipe.write_text(json.dumps(large))
        call("run", recipe, threaded)
        check(threaded, engine, 32, report(serial), 0)
        large["execution"]["cpu_threads"] = 33
        recipe.write_text(json.dumps(large))
        call("validate", recipe, code=2)

        # Reject a forged scalar receipt even if its evidence hash is updated.
        attempt = root / report(root)["runs"][0]["source"]
        path = attempt / "output/evidence.json"
        evidence = read(path)
        evidence["placement"]["cpu_threads"] = 1
        path.write_bytes(json.dumps(evidence).encode())
        outcome = read(attempt / "outcome.json")
        outcome["evidence_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        (attempt / "outcome.json").write_bytes(json.dumps(outcome).encode())
        assert b"CPU thread receipt mismatch" in call("reindex", root, code=2)
