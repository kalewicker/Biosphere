"""Installed multi-step portfolio and nonanticipating baselines."""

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
    from runtime import allocation, portfolio

    base = tmp / "share/biosphere/sdk-templates/open-water"
    config = base / "portfolio.json"
    original = json.loads(config.read_text())
    root = tmp / "portfolio"
    preview = project("portfolio", root, config, "--preview")
    assert not root.exists()
    assert project("portfolio", root, config) == preview
    reg, decision = preview["registration"], preview["decision"]
    a, b, c = [batch["task"] for batch in reg["batches"]]
    assert decision["next_task"] == a and decision["greedy"]["task"] == b
    assert decision["candidates"][0]["next_probability"] == {b: 0.75, c: 0.25}
    # Compute the optimal fixed two-batch return by pooling all nine pairs.
    model = decision["posterior"]["fast"]
    merged = {"discovery": {"paired": 9}, "counts": {"paired": 9}, "ticks": 441}
    fixed = allocation.value(model, merged, reg["questions"]["fast"])["net"]
    assert math.isclose(decision["fixed"]["net"], fixed)
    assert decision["adaptive"]["net"] > max(fixed, decision["greedy"]["net"])
    assert "finish" in project("advance", root, code=2)
    project("run", root)
    config.write_text(json.dumps(dict(original, horizon=1)))
    assert "inputs changed" in project("advance", root, code=2)
    config.write_text(json.dumps(original))
    one = project("advance", root)
    assert one["charged_ticks"] == 147 and one["next_task"] == c, one
    assert one["posterior"]["slow"] == decision["posterior"]["slow"]
    assert one["posterior"]["fast"]["paired"]["a"] == 4
    project("run", root)
    final = project("advance", root)
    assert final["charged_ticks"] == 441 and final["decision"] == "exhausted"
    assert final["spending"]["slow"]["ticks"] == 294 and set(final["evidence"]) == {"slow", "fast"}
    assert set(project("status", root)["tasks"]) == {a, c}
    assert project("advance", root) == final
    outcome = next((root / "attempts").glob("*/result/outcome.json"))
    outcome.write_bytes(outcome.read_bytes() + b" ")
    assert "changed evidence" in project("advance", root, code=2)

    # Single step, tight resource caps, and stopping can all change the policy.
    single = portfolio.decide(dict(reg, horizon=1), [])
    assert single["adaptive"] == single["greedy"] and single["next_task"] == b
    assert portfolio.decide(dict(reg, max_ticks=146), [])["decision"] == "exhausted"
    limited = portfolio.decide(dict(reg, limits={"disk_mib": reg["batches"][0]["disk_mib"]}), [])
    assert limited["next_task"] == a and limited["blocked"][c] == ["disk"]
    three = portfolio.decide(dict(reg, horizon=3, max_ticks=735), [])
    assert three["adaptive"]["net"] + 1e-12 >= max(three["fixed"]["net"], three["greedy"]["net"])
    assert three["adaptive"]["net"] > decision["adaptive"]["net"]
    for question in reg["questions"].values():
        question["tick_price"] = 1
    assert portfolio.decide(reg, [])["decision"] == "low_value"

    # Confirmation contributes attempted blocks only with complete discovery.
    group = allocation.posterior({"attempted": 0, "vectors": []}, "AB", 1)
    models = {"low": group, "high": group}
    batch = {"discovery": {"low": 2, "high": 2}, "counts": {"low": 4, "high": 4}, "ticks": 568}
    branches = list(portfolio.outcomes(models, batch))
    assert math.isclose(sum(p for p, _, _ in branches), 1)
    assert math.isclose(sum(p for p, n, _ in branches if n == (4, 4)), 1 / 9)
    for metric, name in [
        ("mean_variance", "effect_gain"),
        ("completion_variance", "completion_gain"),
    ]:
        expected = sum(p * portfolio.update(models, n, k)["low"][metric] for p, n, k in branches)
        gain = allocation.value(models, batch, reg["questions"]["fast"])["strata"]["low"][name]
        assert math.isclose(group[metric] - expected, gain)
    mixed = dict(
        original,
        max_ticks=715,
        questions=[
            dict(original["questions"][0], designs=["short-expansion.json"]),
            dict(
                original["questions"][1],
                id="interaction",
                manifest="factorial.json",
                term="AB",
                designs=["factors.json"],
                weight=1,
            ),
        ],
    )
    config.write_text(json.dumps(mixed))
    preview = project("portfolio", tmp / "mixed", config, "--preview")["decision"]
    assert preview["candidates"][1]["next_probability"] == {a: 1.0}
    assert len(preview["candidates"][1]["branches"]) == 17
    original["questions"][1]["designs"] = ["design.json"]
    config.write_text(json.dumps(original))
    assert "reused portfolio" in project("portfolio", tmp / "bad", config, code=2)
