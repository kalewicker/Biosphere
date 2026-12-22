"""Installed planning, exact rejection rules, fixed attrition and executable exports."""

import json
import math
import random
import subprocess
import sys
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def project(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, check=False, timeout=120
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-500:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def check_tests():
    from runtime import effects, power, replication

    # Six pairs can reject in the positive direction only when all six
    # differences are positive. Independent Gaussian differences give a closed form.
    assumptions = {"means": 1, "measurement_sd": 0.5, "founder_sd": 0.8}
    spec = {"seed": 713, "term": "paired", "trials": 8192}
    mask, exact = power.simulate(spec, assumptions, "paired", 6, 0)
    expected = (0.5 + 0.5 * math.erf(1 / math.sqrt(2 * (0.8**2 + 2 * 0.5**2)))) ** 6
    assert not exact and abs(expected - mask.bit_count() / 8192) < 0.02

    rng = random.Random(970)
    for n in range(2, 13):
        for sign in (-1, 0, 1):
            values = [sign * rng.randint(-4, 6) for _ in range(n)]
            exact = replication.inference(list(map(Q, values)))
            assert power.tails(values, 0)[0] == Q(exact["two_sided_p"])
            for high in range(2, n - 1):
                groups = [False] * (n - high) + [True] * high
                gap = effects.subgroup(list(map(Q, values)), groups)
                assert power.tails(values, high)[1] == Q(gap["two_sided_p"])
        if n >= 4:
            high = n // 2
            columns = [[rng.randint(-1, 7) for _ in range(n)] for _ in range(3)]
            blocks = [
                {
                    "stratum": "high" if i >= n - high else "low",
                    "effects": dict(zip(power.TERMS, row)),
                }
                for i, row in enumerate(zip(*columns))
            ]
            for key, test in effects.analyze(blocks)["tests"].items():
                assert power.decision(columns, high, key) == test["reject"]


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime import power

    check_tests()
    base = tmp / "share/biosphere/sdk-templates/open-water"
    manifest = base / "power-project.json"
    params = base / "power.json"
    output = tmp / "proposal"
    original = json.loads(params.read_text())
    report = project("power", manifest, params, "--export", output)
    assert json.loads((output / "power.json").read_text()) == report
    selected = report["recommended"]
    assert len(report["candidates"]) == 25
    assert math.isclose(report["simultaneous_95_radius"], math.sqrt(math.log(2000) / 1024))
    assert selected["cost"]["founders"] == 20
    assert selected["cost"]["runs"] == 120 and selected["cost"]["ticks"] == 1420
    assert selected["allocation"] == {
        p: {"low": 5, "high": 5} for p in ("discovery", "confirmation")
    }
    assert selected["worst_lower"] >= 0.75
    assert all(not c["qualifies"] for c in report["candidates"] if c["cost"]["ticks"] < 1420)
    assert any("max_ticks" in c["cost"]["blocked"] for c in report["candidates"])
    assert any(
        c["scenarios"]["stress"]["power"] >= 0.75
        and not c["qualifies"]
        and not c["cost"]["blocked"]
        for c in report["candidates"]
    )
    # Compare the selected scenario against separate per-cohort decision bitmaps.
    scenario = original["scenarios"]["stress"]
    a, b = [
        power.simulate(original, scenario, phase, 5, 5)[0]
        for phase in ("discovery", "confirmation")
    ]
    assert selected["scenarios"]["stress"]["conditional_power"] == (a & b).bit_count() / 512
    assert math.isclose(
        selected["scenarios"]["stress"]["power"], (a & b).bit_count() / 512 * 0.999**120
    )
    assert project("power", manifest, params) == report
    plan = project("plan", output / "project.json")["tasks"][0]
    assert plan["study"] == report["selected_study"]
    assert plan["disk_mib"] == selected["cost"]["disk_mib"]
    assert len(plan["jobs"]) == 120
    assert not list(tmp.rglob("journal.sqlite"))

    # Exhaustive high/low search for a moderation endpoint with no simulation noise.
    case = {
        "means": {"low": {"A": 0, "B": 0, "AB": 1}, "high": {"A": 0, "B": 0, "AB": -1}},
        "founder_sd": 0,
        "measurement_sd": 0,
        "missing_per_run": 0,
    }
    moderator = dict(original, term="AB_moderation", scenarios={"separated": case}, max_ticks=2000)
    params.write_text(json.dumps(moderator))
    mod = project("power", manifest, params)
    assert len(mod["candidates"]) == 625
    assert mod["recommended"]["cost"]["founders"] == 18
    assert mod["recommended"]["worst_lower"] == 1
    assert all(set(v.values()) == {4, 5} for v in mod["recommended"]["allocation"].values())

    # Exact paired cutoff and attrition. Fewer than six pairs cannot reject at 5%.
    manifest = base / "replicated.json"
    paired = dict(
        original, term="paired", scenarios={"effect": dict(case, means=-1, missing_per_run=0.01)}
    )
    params.write_text(json.dumps(paired))
    result = project("power", manifest, params)
    assert [c["worst_lower"] for c in result["candidates"][:-1]] == [0] * 4
    assert math.isclose(result["recommended"]["worst_lower"], 0.99**24)
    assert result["recommended"]["cost"]["ticks"] == 294
    paired["target_power"] = 0.8
    params.write_text(json.dumps(paired))
    none = tmp / "none"
    assert project("power", manifest, params, "--export", none)["recommended"] is None
    assert sorted(p.name for p in none.iterdir()) == ["power.json"]
    for change, msg in [
        ({"target_power": True}, "invalid power"),
        ({"trials": 0}, "integer"),
        ({"term": "A"}, "unsupported"),
    ]:
        params.write_text(json.dumps(dict(paired, **change)))
        assert msg in project("power", manifest, params, code=2)

    # A smaller selection can fit even if admission rejects the entire pool.
    manifest = base / "power-project.json"
    doc = json.loads(manifest.read_text())
    doc["limits"]["disk_mib"] = 306
    manifest.write_text(json.dumps(doc))
    assert "capacity" in project("plan", manifest, code=2)
    params.write_text(json.dumps(moderator))
    limited = project("power", manifest, params)
    assert limited["recommended"]["cost"]["founders"] == 18
    assert any("disk_mib" in c["cost"]["blocked"] for c in limited["candidates"])
    doc["limits"]["host_mib"] = 1
    manifest.write_text(json.dumps(doc))
    assert project("power", manifest, params)["feasible_count"] == 0
