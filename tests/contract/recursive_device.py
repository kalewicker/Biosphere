"""Cross-check device cohorts, partial ordered traversal and cross-provider restore."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
example = json.loads((Path(__file__).resolve().parents[2] / "examples/recursive.json").read_bytes())
cases = []


def run(plan, name, parent=None, *, device=True, code=0):
    src.write_text(json.dumps(plan))
    out = tmp / name
    args = [cli, "recursive", src, out]
    if parent:
        args.append(tmp / parent)
    if device:
        if backend == "host-test":
            args = [worker, *args[2:]]
        else:
            args.extend(["--backend", backend])
    p = subprocess.run(args, capture_output=True, check=False, timeout=45)
    assert p.returncode == code, (args, p.stderr)
    if code == 2:
        assert not p.stdout and not out.exists()
        return None
    result = json.loads(p.stdout)
    assert result == json.loads((out / "report.json").read_bytes())
    data = (out / "state.bin").read_bytes()
    assert len(data) == result["checkpoint_bytes"]
    assert hashlib.sha256(data).hexdigest() == result["state_sha256"]
    return result, data


def compare(name, plan, code=0, parent=None):
    cpu, expected = run(plan, name + "-cpu", parent, device=False, code=code)
    gpu, data = run(plan, name, parent, code=code)
    placement = gpu.pop("placement")
    assert gpu == {**cpu, "backend": backend} and data == expected
    assert placement["backend"] == backend and placement["operation"] == "recursive.frontier.v1"
    assert placement["device"] and placement["runtime"] and placement["group_width"] > 0
    assert placement["growth_dispatches"] == gpu["generation"] - gpu["start"]
    assert placement["gather_dispatches"] >= 2
    assert (
        placement["dispatches"] == placement["growth_dispatches"] + placement["gather_dispatches"]
    )
    assert placement["device_buffer_bytes"] == 32 * (gpu["nodes"] + min(plan["visit_cap"], 16384))
    cases.append(
        {
            "case": name,
            "placement": placement,
            **{k: gpu[k] for k in ("generation", "stop_reason", "state_sha256", "once", "unfold")},
        }
    )
    return gpu


with TemporaryDirectory() as directory:
    tmp = Path(directory)
    src = tmp / "plan.json"
    seed = compare("seed", {**example, "generations": 0, "unfold_depth": 2})
    assert (
        seed["once"]["visits"] == 3 and seed["once"]["links"] == 4 and seed["unfold"]["visits"] == 8
    )
    limited = compare("limited", example, 1)
    assert limited["generation"] == 3 and limited["stop_reason"] == "node_cap"
    wider = {**example, "node_cap": 33}
    direct = compare("direct", wider)
    for parent in ("limited", "limited-cpu"):
        resumed = compare("resume-" + parent + "-child", wider, parent=parent)
        assert (
            resumed["state_sha256"] == direct["state_sha256"]
            and resumed["unfold"] == direct["unfold"]
        )
        assert resumed["parent_sha256"] == limited["state_sha256"]
    for key, bound in (("workspace_bytes", 1600), ("checkpoint_bytes", 672), ("frontier_cap", 16)):
        stopped = compare(key, {**wider, key: bound - 1}, 1, "limited")
        assert stopped["stop_reason"] == key and stopped["generation"] == 3
        assert stopped["state_sha256"] == limited["state_sha256"]
    for cap in (1, 2, 7, 17, 16385):
        r = compare(f"partial-{cap}", {**wider, "visit_cap": cap, "unfold_depth": 64})
        assert r["unfold"]["budget_stop"] and r["unfold"]["visits"] <= cap
    maximum = {
        **example,
        "node_cap": 1048576,
        "frontier_cap": 1048576,
        "generations": 32,
        "workspace_bytes": 2**32 - 1,
        "checkpoint_bytes": 2**32 - 1,
        "visit_cap": 4000000,
        "unfold_depth": 64,
    }
    full = compare("largest", maximum, 1)
    assert full["once"]["visits"] == 524289 and full["once"]["links"] == 786433
    assert full["unfold"]["budget_stop"] and full["generation"] == 18
    forged = tmp / "forged"
    forged.mkdir()
    damaged = bytearray((tmp / "limited/state.bin").read_bytes())
    damaged[-4] = 1
    (forged / "state.bin").write_bytes(damaged)
    (forged / "report.json").write_text(
        json.dumps({"state_sha256": hashlib.sha256(damaged).hexdigest()})
    )
    run(wider, "bad", "forged", code=2)
    run({**example, "visit_cap": 0}, "zero", code=2)
    if backend != "host-test":
        family = json.loads(
            subprocess.check_output(
                [cli, "project", "families", "--run", "SUB10", "--backend", backend], timeout=30
            )
        )[0]
        assert family["view"]["placement"]["growth_dispatches"] == 3
        assert family["null_view"]["placement"]["growth_dispatches"] == 0

Path(receipt).write_text(
    json.dumps(
        {
            "backend": backend,
            "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
            "cases": cases,
            "status": "passed",
        },
        indent=2,
    )
    + "\n"
)
