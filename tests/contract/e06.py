"""Controlled E06 cases. Require positive evidence and test the corresponding confounders."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from science.measurements import evaluate
from science.measurements.campaign import translated

CLI, BACKEND = Path(sys.argv[1]), sys.argv[2]
TOOL = [sys.executable, "-m", "science.measurements"]
EXAMPLES = ROOT / "examples"
checked = {}
controls = []


def call(*args, code=0):
    p = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, timeout=50)
    assert p.returncode == code, (args, p.stdout, p.stderr)
    return p.stderr


def read(path):
    return json.loads(path.read_bytes())


def fingerprint(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


def histograms(tmp):
    source = EXAMPLES / "histograms.json"
    folder = tmp / "histograms"
    call(*TOOL, "evaluate", source, folder)
    call(*TOOL, "verify", folder)
    runs = read(folder / "report.json")["runs"]
    assert len(runs) == 7
    metrics = {r["run"]: r["measurements"] for r in runs}
    for index, series in enumerate(read(source)["series"]):
        assert evaluate(series)[2] == runs[index]
    for name, total, rich, effective, divergence in (
        ("scale", 1000, 2, 2, 0), ("collapse", 100, 1, 1, .75*math.log(4/3)),
        ("expansion", 100, 4, 4, .75*math.log(4/3)), ("turnover", 100, 2, 2, math.log(2)),
        ("fresh_ids", 2, 2, 2, 0)):
        first, last = metrics[name]
        assert first["effective_diversity"]["value"] == 2
        assert last["total"]["value"] == total and last["richness"]["value"] == rich
        assert math.isclose(last["effective_diversity"]["value"], effective)
        assert math.isclose(last["js_divergence"]["value"], divergence, abs_tol=1e-15)
    assert metrics["fresh_ids"][1]["novelty"]["value"]["new"] == []
    assert metrics["scale"][1]["equal_sample_richness"]["value"] == 2
    empty, missing = metrics["empty"][1], metrics["dropped"][1]
    assert empty["total"] == dict(value=0, status="valid") and empty["richness"]["value"] == 0
    for k in ("proportions", "effective_diversity", "js_divergence"):
        assert empty[k] == dict(value=None, status="empty")
    assert missing["total"] == dict(value=None, status="missing")
    rows = [json.loads(line) for line in (folder / "histograms.jsonl").read_text().splitlines()]
    assert [r["count"] for r in rows if r["run"] == "dropped" and r["time"] == 1] == [None, None]
    assert [r["count"] for r in rows if r["run"] == "empty" and r["time"] == 1] == [0, 0]
    metadata = read(folder / "series.json")
    original = (folder / "series.json").read_bytes()
    metadata["series"][0]["types"]["A"] = "changed dictionary"
    (folder / "series.json").write_text(json.dumps(metadata))
    assert "measurement mismatch" in call(*TOOL, "verify", folder, code=1)
    (folder / "series.json").write_bytes(original)
    md = folder / "report.md"
    assert "producer: census-fixture" in md.read_text()
    md.write_text("changed")
    assert "report mismatch" in call(*TOOL, "verify", folder, code=1)
    (folder / "histograms.jsonl").write_text("")
    assert "digest mismatch" in call(*TOOL, "verify", folder, code=1)


def series(states="abcd", **options):
    base = dict(run="reference", producer="controlled", clock="tick", vocabulary_version="v1",
                types={k: k for k in "ABCD"}, autonomous=True, state_scope="full",
                samples=[dict(time=i, state=k, counts={"A": 5, "B": 5}) for i, k in enumerate(states)])
    return dict(base, **options)


def case(name, data, expected="unknown", reason=None):
    controls.append(deepcopy(dict(data, run=name)))
    result = evaluate(data)[2]
    regime = result["regime"]
    assert regime["primary"] == expected, (name, regime)
    assert expected != "unknown" or regime["reasons"]
    assert reason is None or reason in regime["reasons"], (name, regime)
    checked[name] = dict(primary=expected, reasons=regime["reasons"])
    return result


def regimes():
    case("still", series("abbbbb"), "frozen")
    case("dormant", series("aaaa", scheduled_event=9), reason="scheduled_event")
    cycle = case("oscillator", series("ababab"), "periodic")
    assert cycle["regime"]["evidence"]["period"] == 2
    motion = series("ababab")
    motion["samples"][-1]["moving"] = True
    case("moving", motion, reason="motion_without_stationary_recurrence")
    assert translated({(10, 2), (0, 3)}, {(0, 2), (1, 3)}, 11, 9)
    case("undersampled", series("aaaa", every=2, samples=[dict(time=i*2, state="a", counts={"A": 2})
                                                        for i in range(4)]), reason="sampling_alias_risk")
    case("too_short", series("aba"), reason="insufficient_window")
    viable = series(viability="viable_workers")
    for sample, n in zip(viable["samples"], (4, 2, 0, 0)):
        sample["viable"] = n
    case("loss", viable, "extinction")
    case("representation", dict(viable, representation_changed=True), reason="representation_changed")
    viable["samples"][2]["viable"] = None
    case("detector_failure", viable, reason="viability_unavailable")

    growth = series("abcdef", budget=50)
    for i, s in enumerate(growth["samples"]):
        s["counts"] = {"A": 2**i}
    case("linear_below_cap", growth)
    growth["growth_model"] = "double_live"
    case("budget_forecast", growth, "runaway_growth")
    case("machine_stop", dict(growth, censored=True), reason="resource_censored")
    del growth["budget"], growth["growth_model"]
    for s in growth["samples"]:
        s.update(function=.5, persistence=.8)
    case("treadmill", growth, "growth_treadmill")
    periodic = series("ababab", state_scope="selected")
    for i, s in enumerate(periodic["samples"]):
        s["counts"] = {"A": i+1}
    flags = case("periodic_growth", periodic, "periodic")["regime"]["evidence"]
    assert flags["period"] == 2 and flags["growing"]
    growth["samples"][-1]["counts"] = {"A": 99999, "B": 1}
    case("rare_type", growth)

    channels = series(all_channels=True)
    for s in channels["samples"]:
        s.update(exchange=0, components=["left", "right"])
    case("isolation", channels, "fragmented_isolation")
    case("hidden_field", dict(channels, all_channels=False))
    for s in channels["samples"]:
        s.pop("components")
        s.update(turnover=.05, exchange=2)
    case("ecology", channels, "stable_ecology")
    for s in channels["samples"]:
        s["exchange"] = 0
    case("shared_clock", channels)

    matched = series("abcde", prespecified_change="challenge", change_time=1, all_trials=True)
    for i, s in enumerate(matched["samples"]):
        s.update(score=.2 if not i else .8, control=.2, sham=.25)
    case("adaptation", matched, "adaptive_candidate")
    case("survivors_only", dict(matched, all_trials=False))
    matched["samples"][-1]["score"] = .2
    case("transient", matched)

    novelty = series("abcdef", structural_types=True)
    for i, s in enumerate(novelty["samples"]):
        s.update(counts={"A": 10-min(3, i), **{k: 1 for k in "BCD"[:i]}}, organization=.8)
    result = case("retained", novelty, "generative_candidate")
    assert result["regime"]["evidence"]["retention_times"] == [3, 4, 5]
    assert result["measurements"][2]["novelty"]["value"]["pending"] == ["B", "C"]
    case("arbitrary_ids", dict(novelty, structural_types=False))
    for s in novelty["samples"]:
        s["state"] = "same"
    case("conflicting", novelty, reason="conflicting_detectors")

    logistic = series([str(i) for i in range(64)], dynamics="logistic_r4")
    x, y = .1234, .12340001
    for s in logistic["samples"]:
        s.update(x=x, perturbed=y)
        x, y = 4*x*(1-x), 4*y*(1-y)
    case("sensitive_map", logistic, "chaotic_candidate")
    logistic["samples"][9]["x"] = .5
    case("random_source", dict(logistic, autonomous=False), reason="inconsistent_map")

    for key, sample, status in (("partial", dict(coverage=.5), "incomplete"),
                                ("bad_number", dict(counts={"A": -1}), "invalid_numeric"),
                                ("unknown_type", dict(counts={"Z": 1}), "unsupported")):
        invalid = series("aaaa")
        invalid["samples"][1].update(sample)
        case(key, invalid, reason=status)
    drift = series("aaaa")
    drift["samples"][1]["vocabulary_version"] = "v2"
    case("vocabulary_drift", drift, reason="unsupported")
    rare = series()
    rare["samples"][0]["counts"] = {"A": 2}
    rare["samples"][1]["counts"] = {"A": 2, "B": 2}
    m = evaluate(rare)[2]["measurements"]
    assert math.isclose(m[1]["equal_sample_richness"]["value"], 5/3)
    assert m[0]["equal_sample_richness"]["value"] == 1
    gap = series("aaaa")
    gap["samples"].pop(1)
    result = case("gap", gap, reason="missing")["measurements"]
    assert result[2]["js_divergence"]["value"] is None
    assert result[3]["novelty"]["status"] == "incomplete_history"


def campaigns(tmp):
    results = {}
    for name in ("life", "gray-scott", "hypergraph", "growth", "branches"):
        folder, report = tmp / name, tmp / (name+"-metrics")
        if name == "branches":
            call(CLI, "fork", tmp / "life", EXAMPLES / "life-fork.json", folder)
        else:
            recipe = tmp / (name+".yaml")
            recipe.write_text((EXAMPLES / (name+".yaml")).read_text().replace("backend: cpu", f"backend: {BACKEND}"))
            call(CLI, "run", recipe, folder, code=1 if name == "growth" else 0)
        before = fingerprint(folder)
        call(*TOOL, "observe", folder, report)
        call(*TOOL, "verify", report)
        assert before == fingerprint(folder)
        runs = read(report / "report.json")["runs"]
        assert all(r["provenance"]["backend"] == BACKEND for r in runs)
        results[name] = [r["regime"]["primary"] for r in runs]
        if name == "branches":
            assert results[name] == ["unknown", "unknown", "frozen"]
            assert all(r["regime"]["evidence"]["moving"] for r in runs[:2])
            assert all(len(r["measurements"]) == 37 for r in runs)
            assert all(m["total"]["value"] == 6 for m in runs[2]["measurements"][2:])
        elif name == "growth":
            assert runs[0]["regime"]["evidence"]["projected_next_total"] == 32
            assert runs[0]["regime"]["reasons"] == ["resource_censored"]
        elif name == "gray-scott":
            assert all(m["total"]["value"] == 63 for m in runs[0]["measurements"])
    assert "outside" in call(*TOOL, "observe", folder, folder / "bad", code=1)
    damaged = next(folder.rglob("15.life"))
    damaged.write_bytes(b"corrupt")
    assert "digest mismatch" in call(*TOOL, "observe", folder, tmp / "bad", code=1)
    assert not (tmp / "bad").exists()
    return results


with tempfile.TemporaryDirectory() as scratch:
    tmp = Path(scratch)
    histograms(tmp)
    regimes()
    fixtures = tmp / "controls.json"
    fixtures.write_text(json.dumps(dict(version=1, series=controls)))
    destination = CLI.parent / f"e06-{BACKEND}-controls.json"
    call(*TOOL, "evaluate", fixtures, tmp / "controls")
    call(*TOOL, "verify", tmp / "controls")
    for record, series_input in zip(read(tmp / "controls/report.json")["runs"], controls, strict=True):
        assert record == evaluate(series_input)[2]
    destination.write_bytes(fixtures.read_bytes())
    results = campaigns(tmp)
    receipt = dict(test="E06", backend=BACKEND, histogram_cases=7, controlled=checked,
                   observations=results, unchanged_campaign_files=True)
    (CLI.parent / f"e06-{BACKEND}.json").write_text(json.dumps(receipt, indent=2, sort_keys=True)+"\n")
