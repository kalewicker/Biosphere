"""Installed adaptive sequence, statistical accounting and exact one-step risk reductions."""

import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def project(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, check=False, timeout=120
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
    from runtime import allocation

    base = tmp / "share/biosphere/sdk-templates/open-water"
    path = base / "allocation.json"
    config = json.loads(path.read_text())
    policy = config["allocation"]
    preview = project("sequence", tmp / "screen", path)
    reg = preview["registration"]
    # Three singletons and three pairs fit. No three-batch run fits.
    assert reg["review_bound"] == 6 and reg["max_looks"] == 2
    assert reg["menu_ticks"] == 735 and reg["max_pilot_ticks"] == 588
    assert preview["decision"]["decision"] == "futility"
    large, other, small = preview["decision"]["candidates"]
    assert large["evsi"] == other["evsi"] > small["evsi"] and large["per_tick"] < small["per_tick"]
    assert math.isclose(large["ceiling"], math.sqrt(0.025 / 6))
    assert large["measurements"]["best"]["reads"] == 3
    assert math.isclose(large["measurements"]["options"][0]["contrast_variance"], 0.375)
    assert all(row["blocked"] == ["futility"] for row in [large, small, other])
    for invalid in [
        {"effect_scale": 0},
        {"effect_weight": 2},
        {"tick_price": False},
        {"measurements": {}},
    ]:
        path.write_text(json.dumps(dict(config, allocation=dict(policy, **invalid))))
        assert project("sequence", tmp / "invalid", path, code=2)
    path.write_text(json.dumps(config))

    # A separate software fixture makes both batch sizes eligible.
    params = base / "robust.json"
    params.write_text(json.dumps(dict(json.loads(params.read_text()), target_power=0.02)))
    run = tmp / "run"
    start = project("sequence", run, path)
    assert start["decision"]["next_task"] == "pilot01/valve"
    project("run", run)
    path.write_text(json.dumps(dict(config, allocation=dict(policy, tick_price=0))))
    assert "inputs changed" in project("advance", run, code=2)
    path.write_text(json.dumps(config))
    first = project("advance", run, "--export", tmp / "report")
    assert first["next_task"] == "pilot03/valve" and first["charged_ticks"] == 294
    assert first["posterior"]["paired"]["a"] == 7
    assert first["candidates"][0]["evsi"] < large["evsi"]
    assert first["candidates"][0]["measurements"]["best"]["reads"] == 1
    report = json.loads((tmp / "report/power.json").read_text())
    assert (
        report["sensitivity"]["simulation_alpha"]
        == report["sensitivity"]["per_stratum_alpha"]
        == 0.025 / 6
    )
    assert set(project("status", run)["tasks"]) == {"pilot01/valve", "pilot03/valve"}
    project("run", run)
    final = project("advance", run, "--export", tmp / "final")
    assert final["decision"] == "success" and final["charged_ticks"] == 588
    assert project("advance", run) == final
    context = project("plan", tmp / "final/project.json")["tasks"][0]["forecast"]["sequence"]
    assert context["allocation"] == policy and context["review_bound"] == 6
    assert context["tasks"] == ["pilot01/valve", "pilot03/valve"]

    # Analytic prediction for uniform completion prior, three proposed pairs.
    assert allocation.predictive(1, 1, 3) == [0.25] * 4
    expected = 1 / 12 - sum(allocation.variance(k + 1, 4 - k) for k in range(4)) / 4
    assert math.isclose(small["strata"]["paired"]["completion_gain"], expected)
    assert math.isclose(small["strata"]["paired"]["effect_gain"], (1 / 3 + 1 / 2 + 3 / 5) / 12)

    # Hold mean, budget and prices fixed while changing observed variance.
    reg.update(target_power=0.01, allocation=dict(policy, tick_price=0.000035))

    def choose(values):
        data = {
            "strata": {"paired": {"attempted": 6, "vectors": [{"paired": str(v)} for v in values]}}
        }
        return allocation.decide(reg, ["pilot01/valve"], {}, data)

    assert choose([1] * 6)["next_task"] == "pilot02/valve"
    assert choose([-2, -1, 0, 2, 3, 4])["next_task"] == "pilot03/valve"
    reg["allocation"]["tick_price"] = 1
    assert choose([1] * 6)["decision"] == "low_value"
    reg["limits"]["disk_mib"] = large["disk_mib"] + small["disk_mib"]
    assert choose([1] * 6)["candidates"][-1]["blocked"] == ["disk"]
    reg["max_pilot_ticks"] = 294
    assert choose([1] * 6)["decision"] == "unresolved"

    # A blocked confirmation provides no extra information. Two valid
    # discovery founders in each stratum are required for it to run.
    empty = allocation.posterior({"attempted": 0, "vectors": []}, "AB", 1)
    models = {"low": empty, "high": empty}
    batch = {"counts": {"low": 4, "high": 4}, "discovery": {"low": 2, "high": 2}, "ticks": 568}
    score = allocation.value(models, batch, policy)
    assert math.isclose(score["confirmation_probability"], 1 / 9)
    assert math.isclose(score["strata"]["low"]["expected_valid"], 1 + 1 / 6)
    assert math.isclose(
        score["strata"]["high"]["completion_gain"], 1 / 24 + allocation.variance(3, 1) / 27
    )
    noisy = allocation.posterior({"attempted": 2, "vectors": [{"AB": "-5"}, {"AB": "5"}]}, "AB", 1)
    models["high"] = noisy
    high = dict(batch, counts={"low": 4, "high": 6})
    low = dict(batch, counts={"low": 6, "high": 4})
    assert (
        allocation.value(models, high, policy)["net"] > allocation.value(models, low, policy)["net"]
    )
