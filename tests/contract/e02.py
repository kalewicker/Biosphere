"""Exercise the public, process-separated E02 exchange commands on local hardware."""
import base64
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

BIN = Path(sys.argv[1])
BACKENDS = sys.argv[2:]
HARNESS = Path(__file__).resolve().parents[2] / "benchmarks/e02.py"


def call(*args, code=0):
    proc = subprocess.run([sys.executable, HARNESS, *args], capture_output=True,
                          text=True, timeout=90)
    assert proc.returncode == code, (args, proc.stdout, proc.stderr)
    return proc.stdout + proc.stderr


def payload(path):
    return json.loads(path.read_text())["payload"]


def repack(path, value):
    # Bypass the envelope check to exercise semantic validation independently.
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    path.write_text(json.dumps(dict(payload=value, sha256=hashlib.sha256(raw).hexdigest())))


def exercise(folder):
    bundles, receipts = {}, []
    for source in BACKENDS:
        bundle = folder / f"{source}.json"
        call("export", "--bin", BIN, source, bundle)
        bundles[source] = bundle
    for src, dst in itertools.product(BACKENDS, repeat=2):
        receipt = folder / f"{src}-{dst}.json"
        call("verify", "--bin", BIN, dst, bundles[src], receipt)
        receipts.append(receipt)
    output = folder / "matrix.json"
    call("matrix", output, *receipts)
    report = payload(output)
    passed = 3 * len(BACKENDS)**2
    assert report["totals"] == dict(passed=passed, failed=0, unstarted=48-passed)
    for key, case in report["cases"].items():
        src, dst, world = key.split("/")
        if src in BACKENDS and dst in BACKENDS:
            assert case["status"] == "passed"
            assert case["frames"] == {"L1": 45, "F1": 16, "H1": 2}[world]
            assert case["restored_sha256"] == payload(bundles[src])["exports"][world]["run"]["sha256"]
            if world == "F1":
                assert case["field_error"]["values"] == 126
                assert case["field_error"]["max_bound_fraction"] <= 1
            else:
                assert case["final_sha256"] == report["cases"]["cpu/cpu/" + world]["final_sha256"]
        else:
            assert case["status"] == "unstarted"
    assert len(report["field_vs_same_backend"]) == len(BACKENDS)*(len(BACKENDS)-1)
    return bundles["cpu"], receipts[0]


def negatives(tmp, bundle, receipt):
    rejected = tmp / "rejected.json"
    bad = tmp / "bad.json"
    def invalid_export(expected):
        assert expected in call("verify", "--bin", BIN, "cpu", bad, rejected, code=1)
        assert not rejected.exists()
    bad.write_text(bundle.read_text().replace('"source": "cpu"', '"source": "cuda"'))
    invalid_export("exchange digest mismatch")
    changed = payload(bundle)
    changed["exports"]["H1"]["point"] = 2
    repack(bad, changed)
    invalid_export("wrong exchange point")
    changed = payload(bundle)
    entry = changed["exports"]["L1"]
    raw = bytearray(base64.b64decode(entry["data"]))
    raw[-1] ^= 1
    entry["data"] = base64.b64encode(raw).decode()
    entry["run"]["sha256"] = hashlib.sha256(raw).hexdigest()
    repack(bad, changed)
    invalid_export("grid mismatch")
    changed = payload(bundle)
    entry = changed["exports"]["F1"]
    raw = bytearray(base64.b64decode(entry["data"]))
    raw[-4:] = b"\x00\x00\xc0\x7f"
    entry["data"] = base64.b64encode(raw).decode()
    entry["run"]["sha256"] = hashlib.sha256(raw).hexdigest()
    repack(bad, changed)
    invalid_export("nonfinite F1")
    assert "duplicate case" in call("matrix", rejected, receipt, receipt, code=1)
    changed = payload(receipt)
    changed["cases"]["F1"]["continuation"]["backend"] = "metal"
    repack(bad, changed)
    assert "inconsistent backend" in call("matrix", rejected, bad, code=1)
    changed = payload(receipt)
    changed["cases"]["F1"]["frames"].pop()
    repack(bad, changed)
    assert "continuation" in call("matrix", rejected, bad, code=1)
    assert not rejected.exists()
    partial = tmp / "partial.json"
    call("matrix", partial, receipt, "--require-complete", code=1)
    assert payload(partial)["totals"]["unstarted"] == 45
    # Only CPU workers are present in this directory. A GPU request must fail.
    for worker in BIN.glob("biosphere-*"):
        if worker.name in ("biosphere-life", "biosphere-field", "biosphere-hypergraph"):
            (tmp / worker.name).symlink_to(worker)
    failed = tmp / "failed.json"
    call("verify", "--bin", tmp, "cuda", bundle, failed, code=1)
    assert all("worker unavailable" in c["error"] for c in payload(failed)["cases"].values())
    call("matrix", rejected, failed, receipt, code=1)
    assert payload(rejected)["totals"] == dict(passed=3, failed=3, unstarted=42)


def transferred(tmp):
    archive = HARNESS.parent / "receipts/e02"
    # Recheck the public evidence without requiring any device SDK.
    rebuilt = tmp / "rebuilt.json"
    call("matrix", rebuilt, *sorted(archive.glob("*-*.json")))
    assert payload(rebuilt) == payload(archive / "matrix.json")
    apple = HARNESS.with_name("apple_e02.py")
    routes = sorted(archive.glob("*-*.json"))

    def check_profile(paths, code):
        proc = subprocess.run([sys.executable, "-B", apple, *paths], text=True,
                              capture_output=True, timeout=30, check=False)
        assert proc.returncode == code, (proc.stdout, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout else None

    result = check_profile(routes, 0)
    assert result["passed"] and len(result["required"]) == 12
    assert len(result["deferred"]) == 36
    assert result["historical_totals"] == payload(rebuilt)["totals"]
    for missing in routes:
        partial = check_profile([p for p in routes if p != missing], 2)
        assert not partial["passed"]
        assert {k for k, v in partial["required"].items() if v == "unstarted"} == {
            missing.stem.replace("-", "/") + "/" + world for world in ("L1", "F1", "H1")
        }
    assert check_profile(routes + routes[:1], 1) is None

    for src in ("cpu", "metal"):
        # On CI the source and destination are physically separate machines.
        path = tmp / f"from-{src}.json"
        call("verify", "--bin", BIN, "cpu", archive / (src + ".json"), path)
        receipt = payload(path)
        assert all(c["status"] == "passed" for c in receipt["cases"].values())


# Keep portable exports and receipts in the ignored build tree. Never reuse stale results.
folder = Path(tempfile.mkdtemp(prefix="e02-" + BACKENDS[-1] + "-", dir=BIN))
print("E02 artifacts:", folder, flush=True)
source, result = exercise(folder)
if len(BACKENDS) == 1:
    with tempfile.TemporaryDirectory() as negative:
        negatives(Path(negative), source, result)
        transferred(Path(negative))
