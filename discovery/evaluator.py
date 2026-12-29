"""Read-only DIS03 evidence and continuation preflight over nonoverlapping censuses."""

import hashlib
import json
from itertools import pairwise
from pathlib import Path

from science.measurements import dynamics, histograms, regimes
from science.measurements.histograms import number, require

DETECTORS = (
    "frozen",
    "periodic",
    "chaotic_candidate",
    "noisy",
    "extinction",
    "runaway_growth",
    "growth_treadmill",
    "fragmented_isolation",
    "stable_ecology",
    "adaptive_candidate",
    "generative_candidate",
)
DEFAULTS = {"warmup": 2, "enter": 3, "exit": 2, "survival": 2}


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def unit(v):
    return number(v) and 0 <= v <= 1


def integer(v):
    return type(v) is int and v >= 0


def named(v):
    return isinstance(v, str) and bool(v.strip())


def check(name, meta, metrics, start, end):
    """Return positive, negative or unavailable evidence without masking other tests."""
    rows = meta["samples"][start:end]
    measures = metrics[start:end]
    totals = [m["total"]["value"] for m in measures]
    evidence = {}

    def result(value, reason=None):
        return {"value": value, "reason": None if value else reason, "evidence": evidence}

    def trace(key, valid):
        xs = [s.get(key) for s in rows]
        evidence[key] = xs
        return xs if all(valid(v) for v in xs) else None

    if name in ("frozen", "periodic"):
        states = trace("state", named)
        if not states or meta.get("state_scope") != "full" or meta.get("autonomous") is not True:
            return result(None, "full_autonomous_state_required")
        if meta.get("scheduled_event") is not None or meta.get("pending_changes") is not False:
            return result(None, "pending_changes_not_excluded")
        if "periodic_grid" in meta:
            grid = meta["periodic_grid"]
            if not (
                isinstance(grid, list)
                and len(grid) == 2
                and all(integer(v) and v > 0 for v in grid)
                and grid[0] * grid[1] * len(states) <= 50000
                and all(len(s) == grid[0] * grid[1] and set(s) <= {"0", "1"} for s in states)
            ):
                return result(None, "invalid_periodic_grid")
            motion = dynamics.recurrence([bytes(map(int, s)) for s in states], *grid, True)
            evidence["recurrence"] = motion
            if motion["classification"] in ("translated_periodic", "ambiguous_translation"):
                return result(None, "translated_motion")
        if any(s.get("moving") for s in rows):
            return result(None, "translated_motion")
        lag = 1 if name == "frozen" else meta.get("lag")
        evidence["lag"] = lag
        if not integer(lag) or (name == "periodic" and lag < 2) or len(states) < 3 * lag:
            return result(None, "insufficient_cycles_or_invalid_lag")
        if name == "frozen" and meta.get("absorbing") is not True:
            return result(None, "absorption_unverified")
        if states[lag:] != states[:-lag] or (lag > 1 and len(set(states)) == 1):
            return result(False, "no_recurrence")
        if any(
            totals[i] != totals[i - lag]
            or measures[i]["proportions"] != measures[i - lag]["proportions"]
            for i in range(lag, len(states))
        ):
            return result(None, "inconsistent_full_state")
        return result(True)

    if name == "chaotic_candidate":
        if (
            meta.get("dynamics") != "logistic_r4"
            or meta.get("autonomous") is not True
            or meta.get("random_source")
        ):
            return result(None, "unsupported_dynamics")
        # Reuse the E06 paired map test. Isolate unrelated optional detector inputs.
        paired = [{k: s.get(k) for k in ("time", "x", "perturbed")} for s in rows]
        checked = regimes.classify(
            {"samples": paired, "dynamics": "logistic_r4", "every": 1, "autonomous": True}, measures
        )
        evidence.update(checked["evidence"], paired=paired)
        for reason in ("invalid_dynamics_test", "inconsistent_map"):
            if reason in checked["reasons"]:
                return result(None, reason)
        return result("chaotic_candidate" in checked["candidates"], "insufficient_divergence")

    if name == "noisy":
        bits = trace("bit", lambda v: integer(v) and v <= 1)
        if not named(meta.get("random_source")) or not bits or len(bits) < 32:
            return result(None, "known_random_source_and_32_bits_required")
        p = sum(bits) / len(bits)
        changes = sum(x != y for x, y in pairwise(bits)) / (len(bits) - 1)
        evidence.update(fraction_ones=p, switch_fraction=changes)
        return result(0.25 <= p <= 0.75 and 0.25 <= changes <= 0.75, "biased_or_persistent")

    if name == "extinction":
        viable = trace("viable", integer)
        if not named(meta.get("viability")) or viable is None:
            return result(None, "viability_unavailable")
        if meta.get("dormant_seeds") is not False or meta.get("immigration") is not False:
            return result(None, "recolonization_not_excluded")
        previous = [
            s.get("viable")
            for i, s in enumerate(meta["samples"][:start])
            if metrics[i]["total"]["status"] == "valid"
        ]
        evidence["previously_present"] = any(integer(v) and v > 0 for v in previous)
        return result(evidence["previously_present"] and max(viable) == 0, "no_verified_loss")

    if name in ("growth_treadmill", "runaway_growth"):
        growing = all(a < b for a, b in pairwise(totals))
        evidence["growing"] = growing
        if name == "runaway_growth":
            budget = meta.get("budget")
            model = meta.get("growth_model", "linear")
            if not number(budget) or budget <= 0 or model not in ("linear", "double_live"):
                return result(None, "invalid_budget_or_forecast")
            forecast = 2 * totals[-1] - (0 if model == "double_live" else totals[-2])
            evidence.update(forecast=forecast, budget=budget, model=model)
            return result(growing and forecast > budget, "below_limit_or_no_growth")
        persistence = trace("persistence", unit)
        function = trace("function", unit)
        js = [m["js_divergence"]["value"] for m in measures[1:]]
        evidence["js_divergence"] = js
        if not persistence or not function or None in js:
            return result(None, "incomplete_plateau_metrics")
        return result(
            growing and max(js) == 0 and len(set(persistence)) == len(set(function)) == 1,
            "no_joint_plateau",
        )

    if name in ("fragmented_isolation", "stable_ecology"):
        exchange = trace("exchange", integer)
        groups = trace(
            "components",
            lambda v: isinstance(v, list) and all(named(x) for x in v) and len(v) == len(set(v)),
        )
        if (
            not exchange
            or not groups
            or meta.get("all_channels") is not True
            or meta.get("influence_tested") is not True
        ):
            return result(None, "incomplete_influence_test")
        stable = len(groups[0]) >= 2 and all(set(c) == set(groups[0]) for c in groups)
        if name == "fragmented_isolation":
            return result(stable and max(exchange) == 0, "exchange_or_component_change")
        turnover = trace("turnover", unit)
        if not turnover or meta.get("common_forcing_excluded") is not True:
            return result(None, "turnover_or_forcing_unresolved")
        return result(
            stable
            and min(exchange) > 0
            and max(turnover) <= 0.1
            and all(m["richness"]["value"] >= 2 for m in measures),
            "unstable_or_no_interaction",
        )

    if name == "adaptive_candidate":
        change = meta.get("change_time")
        if (
            not named(meta.get("prespecified_change"))
            or not integer(change)
            or not all(
                meta.get(k) is True
                for k in (
                    "all_trials",
                    "equal_exposure",
                    "fixed_distribution",
                    "independent_controls",
                )
            )
        ):
            return result(None, "unmatched_challenge")
        index = change - meta["samples"][0]["time"]
        if not 0 < index <= start or metrics[index - 1]["total"]["status"] != "valid":
            return result(None, "missing_pre_or_post_challenge")
        gains = []
        for key in ("score", "control", "sham"):
            base = meta["samples"][index - 1].get(key)
            xs = trace(key, unit)
            if not unit(base) or not xs:
                return result(None, "incomplete_challenge_scores")
            evidence[key + "_baseline"] = base
            gains.append([x - base for x in xs])
        advantage = min(a - max(0, b, c) for a, b, c in zip(*gains, strict=True))
        evidence["minimum_adjusted_gain"] = advantage
        return result(advantage > 0, "no_sustained_advantage")

    organization = trace("organization", unit)
    function = trace("function", unit)
    null = trace("shuffled_function", unit)
    null_births = trace("shuffled_retained", integer)
    if not all(
        meta.get(k) is True
        for k in ("structural_types", "independent_function", "shuffled_control")
    ):
        return result(None, "structural_and_functional_controls_required")
    if (
        not organization
        or not function
        or not null
        or not null_births
        or any(m["novelty"]["status"] != "valid" for m in measures)
    ):
        return result(None, "incomplete_innovation_evidence")
    retained = [m["novelty"]["value"]["retained"] for m in measures]
    evidence["retained"] = retained
    return result(
        sum(map(len, retained)) > sum(null_births)
        and len(set(totals)) == 1
        and min(organization) > 0
        and all(a > b for a, b in zip(function, null, strict=True)),
        "no_functional_retention",
    )


def preflight(policy, window):
    """Evaluate stated conditions only. No policy in a dataset grants execution authority."""
    require(isinstance(policy, dict), "invalid action request")
    reasons = []
    target = policy.get("target")
    operation = policy.get("operation")
    permitted = policy.get("permitted")
    cost = policy.get("cost")
    remaining = policy.get("remaining")
    if window["primary"] == "unknown" or target not in window["confirmed"]:
        reasons.append("no_current_confirmation")
    if any(v["value"] is None for v in window["tests"].values()):
        reasons.append("missing_evidence")
    if policy.get("mode") != "act":
        reasons.append("mode_requires_review_or_observation")
    if policy.get("role") != "discovery":
        reasons.append("protected_or_unknown_cohort")
    if policy.get("locked") is not False:
        reasons.append("locked_or_unspecified")
    if policy.get("authorized") is not True:
        reasons.append("no_authority")
    if policy.get("calibrated") is not True:
        reasons.append("uncalibrated")
    if (
        operation not in ("checkpoint", "propose_continuation")
        or not isinstance(permitted, list)
        or operation not in permitted
    ):
        reasons.append("operation_not_permitted")
    if not integer(cost) or cost == 0 or not integer(remaining) or remaining < cost:
        reasons.append("invalid_or_exhausted_budget")
    return {"request": policy, "eligible": not reasons, "issued": False, "reasons": reasons}


def continuous(name, current, prior, metrics, start):
    """Internal agreement on each side of a boundary can conceal a phase reset."""
    previous = prior["tests"][name]["evidence"]
    if name in ("periodic", "frozen"):
        lag = current["lag"]
        return previous["state"][-lag:] == current["state"][:lag] and all(
            metrics[i]["total"] == metrics[i - lag]["total"]
            and metrics[i]["proportions"] == metrics[i - lag]["proportions"]
            for i in range(start, start + lag)
        )
    if name in ("fragmented_isolation", "stable_ecology"):
        return set(previous["components"][-1]) == set(current["components"][0])
    before, after = prior["totals"][-1], metrics[start]["total"]["value"]
    if name == "growth_treadmill":
        return (
            before < after
            and metrics[start]["js_divergence"]["value"] == 0
            and all(previous[k][-1] == current[k][0] for k in ("function", "persistence"))
        )
    if name == "runaway_growth":
        return before < after
    if name == "generative_candidate":
        return before == after
    return True


def evaluate(doc):
    require(
        isinstance(doc, dict)
        and doc.get("schema") == "biosphere.evaluation.v1"
        and doc.keys() <= {"schema", "series", "detectors", "width", "thresholds", "action"},
        "invalid evaluation document",
    )
    names = doc["detectors"]
    require(
        isinstance(names, list)
        and names
        and all(k in DETECTORS for k in names)
        and len(set(names)) == len(names),
        "expected distinct supported detectors",
    )
    width = doc["width"]
    require(integer(width) and 4 <= width <= 256, "expected 4 to 256 samples per window")
    options = doc.get("thresholds", {})
    require(isinstance(options, dict) and options.keys() <= DEFAULTS.keys(), "invalid thresholds")
    cfg = {**DEFAULTS, **options}
    require(all(integer(v) and 1 <= v <= 256 for v in cfg.values()), "invalid evidence duration")
    series = doc["series"]
    require(
        isinstance(series, dict) and isinstance(series.get("samples"), list) and series["samples"],
        "missing census series",
    )
    raw = series["samples"]
    require(
        all(isinstance(s, dict) and integer(s.get("time")) for s in raw)
        and all(a["time"] < b["time"] for a, b in pairwise(raw)),
        "invalid sample order",
    )
    require(raw[-1]["time"] - raw[0]["time"] < 4096, "evaluation exceeds 4096 clock slots")

    # Exclude invalid exposure and detector revisions from subsequent historical baselines too.
    def usable(sample):
        exposure = sample.get("exposure", 1)
        return (
            integer(exposure)
            and exposure == 1
            and sample.get("producer", series["producer"]) == series["producer"]
        )

    meta, rows = histograms.normalize(
        dict(series, samples=[s if usable(s) else dict(s, valid=False) for s in raw])
    )
    provenance = meta.get("provenance", {})
    require(isinstance(provenance, dict), "invalid provenance")
    samples = meta["samples"]
    metrics, _ = histograms.measure(rows, samples, cfg["survival"])
    states = {k: {"hits": 0, "misses": 0, "active": False} for k in names}
    windows = []
    warm = 0
    for start in range(0, len(samples), width):
        end = min(start + width, len(samples))
        block = samples[start:end]
        measures = metrics[start:end]
        statuses = [m["total"]["status"] for m in measures]
        reasons = sorted(set(statuses) - {"valid"})
        if len(block) != width:
            reasons.append("partial_window")
        if meta["every"] != 1:
            reasons.append("sampling_alias_risk")
        if (
            meta.get("failure") is not None
            or meta.get("termination", "completed") != "completed"
            or provenance.get("state", "completed") != "completed"
        ):
            reasons.append("unsuccessful_source")
        if meta.get("censored") or meta.get("right_censored"):
            reasons.append("resource_censored")
        if meta.get("representation_changed") or any(
            s.get("producer", meta["producer"]) != meta["producer"] for s in block
        ):
            reasons.append("representation_changed")
        if any(type(s.get("exposure", 1)) is not int or s.get("exposure", 1) != 1 for s in block):
            reasons.append("incomplete_exposure")
        totals = [m["total"]["value"] for m in measures]
        flags = {}
        if not reasons:
            flags["growing"] = all(a < b for a, b in pairwise(totals))
            states_in_block = [s.get("state") for s in block]
            lag = meta.get("lag")
            if integer(lag) and 2 <= lag <= width // 3 and all(named(s) for s in states_in_block):
                flags["repeated_projection"] = (
                    states_in_block[lag:] == states_in_block[:-lag]
                    and len(set(states_in_block)) > 1
                )
        tests = {}
        if reasons:
            for name in names:
                tests[name] = {"value": None, "reason": "unusable_window", "evidence": {}}
        else:
            for name in names:
                test = check(name, meta, metrics, start, end)
                if (
                    test["value"]
                    and states[name]["hits"]
                    and not continuous(name, test["evidence"], windows[-1], metrics, start)
                ):
                    test.update(value=False, reason="discontinuous_windows")
                tests[name] = test
        warm = 0 if reasons else min(warm + 1, cfg["warmup"] + 1)
        warming = warm <= cfg["warmup"]
        if warming and not reasons:
            reasons.append("warmup")
        positive = [name for name, t in tests.items() if t["value"]]
        conflict = len(positive) > 1 and (
            any(k in positive for k in ("frozen", "extinction"))
            or {"periodic", "chaotic_candidate"} <= set(positive)
        )
        if conflict:
            reasons.append("conflicting_detectors")
        confirmed = []
        for name, state in states.items():
            value = tests[name]["value"]
            if warming or value is None or conflict:
                state.update(hits=0, misses=0)
            elif value:
                state.update(hits=state["hits"] + 1, misses=0)
                if state["hits"] >= max(cfg["enter"], 3 if name == "generative_candidate" else 1):
                    state["active"] = True
                    confirmed.append(name)
            else:
                state.update(hits=0, misses=state["misses"] + 1)
                if state["misses"] >= cfg["exit"]:
                    state["active"] = False
        if not reasons and not confirmed:
            reasons.append("awaiting_persistence" if positive else "no_supported_regime")
        windows.append(
            {
                "interval": [block[0]["time"], block[-1]["time"] + meta["every"]],
                "expected": width,
                "observed": statuses.count("valid"),
                "totals": totals,
                "flags": flags,
                "tests": tests,
                "states": {k: dict(v) for k, v in states.items()},
                "confirmed": confirmed,
                "primary": confirmed[0] if confirmed else "unknown",
                "reasons": reasons,
                "input_sha256": digest(block),
                "census_sha256": digest(
                    rows[start * len(meta["types"]) : end * len(meta["types"])]
                ),
            }
        )
    decision = preflight(doc.get("action", {}), windows[-1])
    decision["interval"] = windows[-1]["interval"]
    decision["evidence_sha256"] = digest(windows)
    return {
        "schema": "biosphere.regimes.v1",
        "input_sha256": digest(doc),
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in map(Path, (__file__, histograms.__file__, regimes.__file__, dynamics.__file__))
        },
        "source": {k: v for k, v in meta.items() if k != "samples"},
        "thresholds": cfg,
        "width": width,
        "windows": windows,
        "decision": decision,
    }
