"""Installed DIS03 policy, hysteresis and paired regime controls."""

import json
import random
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def fixture(name, width=4, **options):
    samples = [{"time": i, "counts": {"A": 5, "B": 5}} for i in range(width * 5)]
    series = dict(base["series"], samples=samples, types={k: k for k in "ABCDE"}, **options)
    action = dict(
        base["action"],
        role="discovery",
        mode="act",
        target=name,
        calibrated=True,
        authorized=True,
        locked=False,
    )
    return dict(base, series=series, detectors=[name], width=width, action=action)


def run(doc):
    raw = json.dumps(doc).encode()
    path = tmp / "data.json"
    path.write_bytes(raw)
    proc = subprocess.run(
        [cli, "project", "regimes", path], capture_output=True, check=False, timeout=20
    )
    assert not proc.returncode and path.read_bytes() == raw, proc.stderr
    result = json.loads(proc.stdout)
    assert result == evaluator.evaluate(doc) and result["decision"]["issued"] is False
    return result


def positive(doc, required):
    name = doc["detectors"][0]
    report = run(doc)
    windows = report["windows"]
    assert [w["primary"] for w in windows] == ["unknown"] * 4 + [name], (name, windows[-1])
    assert windows[0]["reasons"] == ["warmup"] and windows[1]["reasons"] == ["warmup"]
    assert windows[-1]["states"][name]["hits"] == 3
    assert report["decision"]["eligible"], report["decision"]
    for field in required:
        missing = deepcopy(doc)
        del missing["series"]["samples"][-1][field]
        denied = evaluator.evaluate(missing)
        assert (
            not denied["decision"]["eligible"] and denied["windows"][-1]["primary"] == "unknown"
        ), (name, field)
    return windows[-1]["tests"][name]["evidence"]


def abstain(doc, reason=None, **updates):
    changed = deepcopy(doc)
    changed["series"].update(updates)
    result = evaluator.evaluate(changed)
    window = result["windows"][-1]
    assert not result["decision"]["eligible"] and window["primary"] == "unknown", window
    if reason:
        assert reason in window["reasons"] or any(
            test["reason"] == reason for test in window["tests"].values()
        ), window
    return window


def observations(doc):
    return doc["series"]["samples"]


def matrix():
    frozen = fixture("frozen")
    for s in observations(frozen):
        s["state"] = "a"
    positive(frozen, ["state", "counts"])
    abstain(frozen, "pending_changes_not_excluded", scheduled_event=25)
    abstain(frozen, "absorption_unverified", absorbing=False)
    abstain(frozen, "full_autonomous_state_required", autonomous=False)
    reset = deepcopy(frozen)
    for s in observations(reset)[-4:]:
        s["counts"] = {"A": 10}
    abstain(reset, "discontinuous_windows")
    glider = fixture("periodic", 12, lag=4, periodic_grid=[11, 9])
    positions = json.loads(
        (prefix / "share/biosphere/project-runtime/tests/fixtures/expected.json").read_bytes()
    )["torus"]
    glider["series"]["samples"] = [
        {
            "time": t,
            "counts": {"A": 5},
            "state": "".join("1" if [i % 11, i // 11] in live else "0" for i in range(99)),
        }
        for t, live in enumerate(positions[:48])
    ]
    motion = abstain(glider, "translated_motion")["tests"]["periodic"]["evidence"]["recurrence"]
    assert motion["translation"]["period"] == 4 and motion["translation"]["displacement"] == [1, 1]
    periodic = fixture("periodic", 6, lag=2)
    for s in observations(periodic):
        s["state"] = "ab"[s["time"] % 2]
    assert positive(periodic, ["state"])["lag"] == 2
    abstain(periodic, "insufficient_cycles_or_invalid_lag", lag=3)
    observations(periodic)[-1]["moving"] = True
    abstain(periodic, "translated_motion")
    observations(periodic)[-1].pop("moving")
    for s in observations(periodic):
        s["counts"] = {"A": 1 + s["time"]}
    result = abstain(periodic, "inconsistent_full_state")
    assert result["flags"] == {"growing": True, "repeated_projection": True}
    both = deepcopy(periodic)
    both["series"].update(state_scope="selected", budget=18)
    both["detectors"].append("runaway_growth")
    both["action"]["target"] = "runaway_growth"
    mixed = evaluator.evaluate(both)
    assert mixed["windows"][-1]["tests"]["runaway_growth"]["value"]
    assert mixed["windows"][-1]["primary"] == "runaway_growth"
    assert not mixed["decision"]["eligible"]

    chaotic = fixture("chaotic_candidate", 64, dynamics="logistic_r4")
    x = 0.1234
    for s in observations(chaotic):
        if s["time"] % 64 == 0:
            y = x + 1e-8
        s.update(x=x, perturbed=y)
        x, y = 4 * x * (1 - x), 4 * y * (1 - y)
    evidence = positive(chaotic, ["x", "perturbed"])
    assert evidence["finite_lyapunov"] > 0 and evidence["peak_separation"] >= 0.1
    abstain(chaotic, "unsupported_dynamics", random_source="external")
    observations(chaotic)[-1]["x"] = 0.2
    abstain(chaotic, "inconsistent_map")
    noisy = fixture("noisy", 64, random_source="MT19937/17", autonomous=False)
    rng = random.Random(17)
    for s in observations(noisy):
        s["bit"] = rng.getrandbits(1)
    positive(noisy, ["bit"])
    abstain(noisy, "known_random_source_and_32_bits_required", random_source=None)
    for s in observations(noisy):
        s["bit"] = s["time"] % 2
    abstain(noisy, "biased_or_persistent")

    loss = fixture("extinction", viability="workers", dormant_seeds=False, immigration=False)
    for s in observations(loss):
        s["viable"] = int(s["time"] < 8)
    positive(loss, ["viable"])
    for field in ("dormant_seeds", "immigration"):
        abstain(loss, "recolonization_not_excluded", **{field: True})
    abstain(loss, "unsuccessful_source", termination="worker_lost")
    abstain(loss, "representation_changed", representation_changed=True)
    abstain(loss, "unsuccessful_source", provenance={"state": "failed"})
    abstain(loss, "resource_censored", right_censored=True)
    conflict = deepcopy(loss)
    conflict["detectors"].append("frozen")
    for s in observations(conflict):
        s["state"] = "a"
    assert "conflicting_detectors" in run(conflict)["windows"][-1]["reasons"]

    growth = fixture("runaway_growth", budget=12)
    for i, s in enumerate(observations(growth)):
        s.update(counts={"A": i + 1}, persistence=0.9, function=0.4)
    assert positive(growth, ["counts"])["forecast"] == 21
    abstain(growth, "resource_censored", censored=True)
    abstain(growth, "below_limit_or_no_growth", budget=21)
    abstain(growth, "invalid_budget_or_forecast", budget=None)
    growth["detectors"] = ["growth_treadmill"]
    growth["action"]["target"] = "growth_treadmill"
    positive(growth, ["function", "persistence"])
    observations(growth)[-1]["counts"] = {"A": 99999, "B": 1}
    abstain(growth, "no_joint_plateau")

    eco = fixture("fragmented_isolation", all_channels=True, influence_tested=True)
    for s in observations(eco):
        s.update(exchange=0, components=["left", "right"])
    positive(eco, ["exchange", "components"])
    abstain(eco, "incomplete_influence_test", all_channels=False)
    abstain(eco, "incomplete_influence_test", influence_tested=False)
    eco["detectors"] = ["stable_ecology"]
    eco["action"]["target"] = "stable_ecology"
    eco["series"]["common_forcing_excluded"] = True
    for s in observations(eco):
        s.update(exchange=1, turnover=0.1)
    positive(eco, ["exchange", "components", "turnover"])
    abstain(eco, "turnover_or_forcing_unresolved", common_forcing_excluded=False)
    observations(eco)[-1]["exchange"] = 0
    abstain(eco, "unstable_or_no_interaction")

    adaptive = fixture(
        "adaptive_candidate",
        change_time=8,
        prespecified_change="task",
        all_trials=True,
        equal_exposure=True,
        fixed_distribution=True,
        independent_controls=True,
    )
    for s in observations(adaptive):
        s.update(score=0.8 if s["time"] >= 8 else 0.2, control=0.2, sham=0.25)
    positive(adaptive, ["score", "control", "sham"])
    for field in ("all_trials", "equal_exposure", "fixed_distribution", "independent_controls"):
        abstain(adaptive, "unmatched_challenge", **{field: False})
    observations(adaptive)[-1]["control"] = 0.8
    abstain(adaptive, "no_sustained_advantage")

    novel = fixture(
        "generative_candidate",
        structural_types=True,
        independent_function=True,
        shuffled_control=True,
    )
    for i, s in enumerate(observations(novel)):
        types = "ABCDE"[: 1 + i // 4]
        s.update(
            counts={"A": 11 - len(types), **{k: 1 for k in types[1:]}},
            organization=0.6,
            function=0.7,
            shuffled_function=0.2,
            shuffled_retained=0,
        )
    positive(novel, ["organization", "function", "shuffled_function", "shuffled_retained"])
    for field in ("structural_types", "independent_function", "shuffled_control"):
        abstain(novel, "structural_and_functional_controls_required", **{field: False})
    abstain(
        novel,
        "no_functional_retention",
        samples=[dict(s, shuffled_retained=1) for s in observations(novel)],
    )
    for i, s in enumerate(observations(novel)):
        del s["counts"]
        s["objects"] = [{"id": f"color-{i}-{j}", "type_id": "A"} for j in range(10)]
    abstain(novel, "no_functional_retention")


def transitions():
    assert not run(base)["decision"]["eligible"]
    doc = fixture("frozen")
    for s in observations(doc):
        s["state"] = "same"
    original = run(doc)
    custom = run(dict(doc, thresholds={"warmup": 1, "enter": 2, "exit": 1}))
    assert [w["primary"] for w in custom["windows"]] == ["unknown"] * 2 + ["frozen"] * 3
    altered = deepcopy(doc)
    observations(altered)[10]["coverage"] = 0
    assert [w["primary"] for w in run(altered)["windows"]] == ["unknown"] * 5
    for key in doc["action"]:
        modified = deepcopy(doc)
        del modified["action"][key]
        assert not evaluator.evaluate(modified)["decision"]["eligible"], key
    for key, values in {
        "role": ["control", "sham", "validation", "random_reserve"],
        "locked": [True],
        "mode": ["observe", "recommend"],
        "remaining": [0, False],
        "operation": ["delete"],
        "cost": [0, -1, True],
        "target": ["periodic"],
    }.items():
        for value in values:
            action = dict(doc["action"], **{key: value})
            assert not evaluator.evaluate(dict(doc, action=action))["decision"]["eligible"]
    for field, value in [
        ("coverage", 0.5),
        ("exposure", 0),
        ("vocabulary_version", "v2"),
        ("valid", False),
        ("producer", "other"),
    ]:
        changed = deepcopy(doc)
        observations(changed)[-1][field] = value
        abstain(changed)
    half = deepcopy(doc)
    observations(half).pop()
    abstain(half, "partial_window")
    missing = deepcopy(doc)
    del observations(missing)[-2]
    abstain(missing, "missing")
    extra = deepcopy(doc)
    extra["detectors"].append("stable_ecology")
    incomplete = run(extra)
    assert incomplete["windows"][-1]["primary"] == "frozen"
    assert "missing_evidence" in incomplete["decision"]["reasons"]
    for i in range(20, 28):
        observations(doc).append({"time": i, "state": str(i), "counts": {"A": 5, "B": 5}})
    later = run(doc)
    assert later["windows"][:5] == original["windows"]
    assert later["windows"][5]["states"]["frozen"]["active"]
    assert not later["windows"][6]["states"]["frozen"]["active"]
    assert later["windows"][5]["primary"] == "unknown"
    assert not later["decision"]["eligible"]


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    base = json.loads((prefix / "share/biosphere/examples/regimes.json").read_bytes())
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from discovery import evaluator

    matrix()
    transitions()
