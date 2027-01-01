"""Check packaged operation declarations and reject partial or inconsistent device records."""

import json
import runpy
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import qualification as q

cli = Path(sys.argv[1]).resolve()
catalog = q.read(q.CATALOG)
compiled = json.loads(q.run(cli, "operations"))
assert compiled == catalog
render = runpy.run_path(str(ROOT / "scripts/operation_catalog.py"))["render"]
assert (ROOT / "docs/operations.md").read_text() == render(catalog), (
    "Regenerate the reference with python3 scripts/operation_catalog.py"
)
for row in compiled["operations"].values():
    for path in [row["reference"], *row["vectors"]]:
        assert (ROOT / path).exists(), path
for profile, fixture in q.FIXTURES.items():
    plan = json.loads(q.run(cli, "plan", ROOT / f"examples/{fixture}.yaml"))
    assert plan["placement"]["required_operations"] == catalog["profiles"][profile]

folder = ROOT / "benchmarks/receipts/hardware"
cpu = folder / "macos-arm64-cpu.json"
metal = folder / "macos-arm64-metal.json"
linux = folder / "linux-x86_64-cpu.json"
windows = folder / "windows-x64-cpu.json"
win = q.load(windows)
host = q.load(cpu)
device = q.load(metal)
assert win["tests"]["field"]["final_sha256"] == host["tests"]["field"]["final_sha256"]
assert "Windows scalar" in q.matrix([host, device, q.load(linux)])["missing"]
report = q.matrix([host, device, device, q.load(linux), win])
assert report["coverage"]["Windows scalar"]
assert "Windows CUDA" in report["missing"] and "Windows AMD HIP" in report["missing"]
assert report["coverage"]["Linux x86_64 scalar"]
assert report["coverage"]["macOS arm64 scalar"] and report["coverage"]["Metal M1 Pro"]
assert "Metal two families" in report["missing"]
assert len(report["missing"]) == 8
p = subprocess.run(
    [sys.executable, q.__file__, "matrix", cpu, metal, linux, windows, "--require-coverage"],
    capture_output=True,
    check=False,
)
assert p.returncode == 1 and json.loads(p.stdout)["missing"] == report["missing"]

with TemporaryDirectory() as tmp:
    target = Path(tmp) / "invalid.json"
    for path, value in [
        (("status",), "failed"),
        (("probe", "output", 256), 0),
        (("driver",), ""),
        (("probe", "sdk"), None),
        (("host", "build"), "other"),
        (("tests", "field", "measurements", 0, "max_bound_fraction"), 1.01),
        (("tests", "field", "worker_sha256"), "a" * 64),
        (("tests", "life", "cases", 0, "placement", "count_backend"), "cpu"),
        (("tests", "life", "cases", 0, "final_grid_sha256"), "0" * 64),
        (("tests", "hypergraph", "growth_placement", "dispatches"), 0),
        (("tests", "hypergraph", "h1", "1"), "0" * 64),
        (("plans", "life", "placement", "policy"), "prefer"),
        (("plans", "field", "mode"), "fast"),
        (("contract", "catalog"), "0" * 64),
    ]:
        row = deepcopy(device)
        obj = row
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value
        # Deliberately recompute the checksum to exercise semantic validation.
        target.write_text(json.dumps({"record": row, "sha256": q.digest(row)}))
        try:
            q.load(target)
        except ValueError:
            pass
        else:
            raise AssertionError(path)
    for path, value in [
        (("build", "compiler"), "other"),
        (("inventory", "core", "share/biosphere/build-info.json"), "0" * 64),
        (("inventory", "core", "bin/biosphere.exe"), "0" * 64),
        (("inventory", "life", "bin/biosphere-life.exe"), "0" * 64),
        (("contract",), host["contract"]),
    ]:
        row = deepcopy(win)
        obj = row
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value
        row["package_sha256"] = q.digest(row["inventory"])
        try:
            q.validate(row)
        except ValueError:
            pass
        else:
            raise AssertionError(path)
    # Failed collection persists a failure record and will not overwrite it.
    target = Path(tmp) / "failed.json"
    command = [sys.executable, q.__file__, "collect", tmp, "cuda", target]
    assert subprocess.run(command, capture_output=True, check=False).returncode
    failed = target.read_bytes()
    assert json.loads(failed)["record"]["status"] == "failed"
    assert subprocess.run(command, capture_output=True, check=False).returncode
    assert target.read_bytes() == failed
