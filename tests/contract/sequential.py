"""Installed fixed-budget expansion, evidence checks and stopping decisions."""

import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def project(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, timeout=120, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-500:])
    return p.stderr if code == 2 else json.loads(p.stdout)


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime import sequential

    base = tmp / "share/biosphere/sdk-templates/open-water"
    path = base / "sequence.json"
    config = json.loads(path.read_text())
    never = tmp / "never"
    start = project("sequence", never, path)
    reg = start["registration"]
    assert start["decision"]["decision"] == "futility" and not project("status", never)["tasks"]
    assert project("advance", never) == start["decision"]
    assert math.isclose(start["decision"]["remaining"][-1]["ceiling"], math.sqrt(0.0125))
    assert "registered batches" in project("submit", never, base / "replicated.json", code=2)
    for change, reason in [
        ({"max_pilot_ticks": 587}, "tick budget"),
        ({"additional_designs": ["design.json"]}, "overlapping"),
        ({"additional_designs": ["validation-founders.json"]}, "overlapping"),
        ({"assumptions": "empirical.json"}, "robust assumptions"),
    ]:
        path.write_text(json.dumps(dict(config, **change)))
        assert reason in project("sequence", tmp / "bad", path, code=2)
    assert not (tmp / "bad").exists()
    path.write_text(json.dumps(config))

    # Separate synthetic fixture threshold exercises admission on the second look.
    params = base / "robust.json"
    spec = dict(json.loads(params.read_text()), target_power=0.02)
    params.write_text(json.dumps(spec))
    run = tmp / "pilot"
    first = project("sequence", run, path)
    assert first["decision"]["earliest_possible"]["look"] == 2
    assert list(project("status", run)["tasks"]) == ["pilot01/valve"]
    assert "finish" in project("advance", run, code=2)
    project("run", run)
    params.write_text(json.dumps(dict(spec, seed=3)))
    assert "inputs changed" in project("advance", run, code=2)
    params.write_text(json.dumps(spec))
    interim = tmp / "interim"
    one = project("advance", run, "--export", interim)
    assert one["charged_ticks"] == 294 and one["decision"] == "continue"
    assert one["next_task"] == "pilot02/valve" and one["states"]["completed"] == 24
    report = json.loads((interim / "power.json").read_text())
    assert report["recommended"] is None and not (interim / "project.json").exists()
    assert (
        report["sensitivity"]["simulation_alpha"]
        == report["sensitivity"]["per_stratum_alpha"]
        == 0.0125
    )
    receipt = tmp / "receipt.json"
    project("calibrate", run, "pilot01/valve", "--export", receipt)
    assert "advance" in project(
        "power", base / "validation-project.json", params, "--pilot", receipt, code=2
    )
    project("run", run)
    final = tmp / "final"
    two = project("advance", run, "--export", final)
    assert two["charged_ticks"] == 588 and two["decision"] == "success"
    assert two["valid"] == {"paired": 12} and two["states"]["completed"] == 48
    forecast = project("plan", final / "project.json")["tasks"][0]["forecast"]
    assert forecast["sequence"]["tasks"] == ["pilot01/valve", "pilot02/valve"]
    assert forecast["sequence"]["look"] == forecast["sequence"]["max_looks"] == 2
    status = project("status", run)
    assert status["looks"] == [first["decision"], one, two]
    assert project("advance", run) == two and project("status", run)["head"] == status["head"]
    outcome = next((run / "attempts").glob("*/result/outcome.json"))
    outcome.write_bytes(outcome.read_bytes() + b" ")
    assert "changed evidence" in project("advance", run, code=2)

    # Remaining all-success data cannot undo registered losses.
    revised = dict(reg, target_power=0.08)
    assert sequential.decide(revised, 1, {})["decision"] == "continue"
    assert sequential.decide(revised, 1, {"paired": 1})["decision"] == "futility"
    assert sequential.decide(revised, 2, {})["decision"] == "unresolved"
    assert sequential.decide(revised, 1, {}, True)["next_task"] is None
    factorial = dict(
        reg, eligible_sizes=[[8, 8]], batches=[{"counts": {"low": 4, "high": 4}, "ticks": 1}] * 2
    )
    bounds = sequential.outlook(factorial, 0, {})
    assert math.isclose(bounds[1]["ceiling"], (0.025 / 4) ** 2)

    # A failed parent costs the entire planned block and cannot trigger replacement.
    params.write_text(json.dumps(dict(spec, target_power=0.08)))
    first_design = base / "design.json"
    design = json.loads(first_design.read_text())
    design["founders"]["f0"] = {"reserve": 0, "outlet": 0}
    first_design.write_text(json.dumps(design))
    loss = tmp / "loss"
    project("sequence", loss, path)
    project("run", loss, code=1)
    stop = project("advance", loss)
    assert stop["decision"] == "futility" and stop["losses"] == {"paired": 1}
    assert stop["charged_ticks"] == 294 and stop["states"]["unstarted"] == 3
    assert len(project("status", loss)["tasks"]) == 1
