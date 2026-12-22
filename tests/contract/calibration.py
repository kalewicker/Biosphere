"""Installed pilot calibration, sealed forecasts and out-of-sample scoring."""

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
    from runtime import calibration, robust

    base = tmp / "share/biosphere/sdk-templates/open-water"
    pilot = tmp / "pilot"
    receipt = tmp / "pilot.json"
    params = base / "empirical.json"
    proposal = tmp / "proposal"
    manifest = base / "validation-project.json"
    project("submit", pilot, base / "replicated.json")
    project("run", pilot)
    data = project("calibrate", pilot, "replicated/valve", "--export", receipt)
    assert data == json.loads(receipt.read_text())
    stats = data["strata"]["paired"]["statistics"]["paired"]
    assert stats["mean"] == "-9355/14994" and stats["signs"]["negative"] == 6
    assert math.isclose(stats["founder_sd"], 0.17180739264640565)
    assert math.isclose(stats["temporal_rms_sd"], 0.4667322938803924)
    assert stats["measurement_sd"] is None and data["per_founder"]["bytes"] > 0
    assert "no forecast" in project("validate-power", pilot, "replicated/valve", code=2)
    assert "overlap" in project(
        "power", base / "replicated.json", params, "--pilot", receipt, code=2
    )
    design = base / "validation-founders.json"
    orig = json.loads(design.read_text())
    design.write_text(json.dumps(dict(orig, ticks=[6, 10])))
    assert "protocol mismatch" in project("power", manifest, params, "--pilot", receipt, code=2)
    design.write_text(json.dumps(orig))
    plan = ("power", manifest, params, "--pilot", receipt)
    receipt.write_text(json.dumps(dict(data, states={})))
    assert "changed calibration" in project(*plan, code=2)
    receipt.write_text(json.dumps(data))
    report = project(*plan, "--export", proposal)
    assert report == project(*plan)
    assert report["recommended"]["cost"]["founders"] == 6
    assert report["forecast"]["body"]["power"] == 1 and report["warnings"]
    stress = base / "robust.json"
    protected = ("power", manifest, stress, "--pilot", receipt)
    assert "requires --pilot" in project("power", manifest, stress, code=2)
    refused = tmp / "refused"
    result = project(*protected, "--export", refused)
    assert result == project(*protected)
    assert result["recommended"] is None and list(refused.iterdir()) == [refused / "power.json"]
    details = result["candidates"][-1]["sensitivity"]
    assert math.isclose(details["completion_lower"], 0.025)
    assert sorted(f for group in result["sensitivity"]["omission_groups"] for f in group) == [
        f"f{i}" for i in range(6)
    ]
    assert math.isclose(
        result["simultaneous_95_radius"], math.sqrt(math.log(2 * 5 * 12 / 0.025) / 1024)
    )
    for mode in ["zero", "reversed"]:
        # Six strictly negative draws are necessary and sufficient at n=6.
        outcome = details["modes"][mode]
        assert abs(outcome["full_conditional_power"] - 0.9**6) < 0.06
        assert len(outcome["omission_conditional_power"]) == 3
    assert details["lower"] < 0.025 and not details["meets_target"]
    # Exercise the export path at a separate fixture threshold.
    settings = json.loads(stress.read_text())
    stress.write_text(json.dumps(dict(settings, target_power=0.005)))
    allowed = tmp / "allowed"
    admitted = project(*protected, "--export", allowed)
    frozen = admitted["forecast"]["body"]["sensitivity"]
    assert frozen["worst_lower"] == details["lower"]
    assert (
        project("plan", allowed / "project.json")["tasks"][0]["forecast"]["sensitivity"] == frozen
    )
    for invalid in [False, 0, 0.5, -1]:
        stress.write_text(json.dumps(dict(settings, stress_probability=invalid)))
        project(*protected, code=2)

    path = proposal / "project.json"
    selected = json.loads(path.read_text())
    selected["tasks"][0]["forecast"]["body"]["power"] = 0.8
    bad = proposal / "bad.json"
    bad.write_text(json.dumps(selected))
    assert "changed forecast" in project("plan", bad, code=2)
    holdout = tmp / "holdout"
    project("submit", holdout, path)
    path.unlink()
    project("run", holdout)
    score = project("validate-power", holdout, "holdout/valve")
    assert score["forecast"] == report["forecast"]["body"]
    observed = score["actual"]["paired"]
    assert observed["estimate"] == -11 / 21 and observed["covered"]
    assert observed["two_sided_p"] == "1/16" and observed["outside_support"] == 1
    assert score["completed"] and not score["success"]
    assert score["brier"] == 1 and score["completion_brier"] == 0
    assert score["cost_error"]["bytes"] == score["cost"]["bytes"] - 6 * data["per_founder"]["bytes"]
    # A failed source blocks three arms. Estimate attrition once per founder.
    failure = tmp / "failure"
    orig["founders"]["h0"] = {"reserve": 0, "outlet": 0}
    design.write_text(json.dumps(orig))
    fallback = tmp / "second"
    project(*plan, "--export", fallback)
    project("submit", failure, fallback / "project.json")
    project("run", failure, code=1)
    loss = project("calibrate", failure, "holdout/valve")
    assert loss["states"]["unstarted"] == 3 and loss["per_founder"]["seconds"] is None
    assert loss["strata"]["paired"]["patterns"] == {"ok": 5, "control,sham,source,treatment": 1}
    assert calibration.completion(loss, {"paired": (6, 0)}) == (5 / 6) ** 6

    incomplete = project("validate-power", failure, "holdout/valve")
    assert incomplete["actual"]["paired"] is None and not incomplete["success"]
    assert incomplete["brier"] == incomplete["completion_brier"] == 1
    outcome = next((pilot / "attempts").glob("*/result/outcome.json"))
    outcome.write_bytes(outcome.read_bytes() + b" ")
    project(*plan, code=2)

    factorial = tmp / "factorial"
    project("submit", factorial, base / "factorial.json")
    project("run", factorial)
    other = tmp / "other.json"
    result = project("calibrate", factorial, "factorial/timing", "--export", other)
    for label in ("low", "high"):
        rows = result["strata"][label]["vectors"]
        assert len(rows) == 4 and all(set(row) == {"A", "B", "AB"} for row in rows)
    pool = base / "pool.json"
    d = json.loads(pool.read_text())
    for i, phase in enumerate(d["cohorts"]):
        d["cohorts"][phase] = {
            f"g{i}{j}": {"reserve": 36 + 8 * i + j, "outlet": 2 if j < 4 else 6} for j in range(8)
        }
    pool.write_text(json.dumps(d))
    params.write_text(
        json.dumps(
            dict(
                json.loads(params.read_text()),
                term="AB",
                max_ticks=2000,
                target_power=0.5,
                trials=128,
            )
        )
    )
    sized = project("power", base / "power-project.json", params, "--pilot", other)
    assert sized["recommended"]["cost"]["founders"] == 16
    assert set(sized["forecast"]["body"]["phases"]) == {"discovery", "confirmation"}

    # Jointly sampled effects retain a deterministic linear relation.
    from unittest.mock import patch

    from runtime import power

    def verify(columns, high, term):
        assert high == 4 and term == "AB_moderation"
        assert all(a + b == ab for a, b, ab in zip(*columns))
        return True

    paired_vectors = {
        "strata": {
            label: {
                "vectors": [{"A": str(x), "B": str(x + 1), "AB": str(2 * x + 1)} for x in values]
            }
            for label, values in [("low", [0, 1]), ("high", [3, 4])]
        }
    }
    with patch.object(power, "decision", verify):
        mask, forecast = calibration.bootstrap(
            paired_vectors, {"term": "AB_moderation", "seed": 17, "trials": 64}, "discovery", 4, 4
        )
    assert mask.bit_count() == 64 and forecast["mean"] == 6

    # Analytic completion limits, independent of the simulator.
    assert robust.completion_floor(0, 6, 0.025) == 0
    assert math.isclose(robust.completion_floor(1, 2, 0.025), 1 - math.sqrt(0.975))
    assert math.isclose(robust.completion_floor(4, 4, 0.0125) ** 4, 0.0125)

    # Dropping the single influential founder would flip the target direction.
    def sensitivity(values, radius=0.1):
        ids = [str(i) for i in range(len(values))]
        pilot = {
            "strata": {
                "paired": {"valid": len(ids), "vectors": [{"paired": str(v)} for v in values]}
            }
        }
        roster = {"paired": {"planned": ids, "valid": ids}}
        guard = robust.Sensitivity(
            pilot, roster, dict(settings, stress_probability=0.001, trials=512)
        )
        return guard.assess(
            {"paired": (6, 0)}, {"phases": {"paired": {"mean": 1}}, "conditional_power": 1}, radius
        )

    unstable = sensitivity([5, -1, -1])
    assert unstable["lower"] == 0 and unstable["modes"]["observed"]["unstable_groups"] == [0]
    assert not sensitivity([1] * 192)["meets_target"]
    # One fixed allocation and six model comparisons give a narrower radius.
    radius = math.sqrt(math.log(2 * 6 / 0.025) / 1024)
    assert sensitivity([1] * 192, radius)["meets_target"]
    # Factorial bounds share one rate per stratum across both cohorts.
    params.write_text(
        json.dumps(dict(json.loads(params.read_text()), stress_probability=0.1, trials=64))
    )
    guarded = project("power", base / "power-project.json", params, "--pilot", other)
    assert guarded["recommended"] is None
    assert math.isclose(guarded["candidates"][-1]["sensitivity"]["completion_lower"], 0.0125**4)
