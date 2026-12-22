"""Calibrate from checked founder records and score pre-submission forecasts."""

import json
import math
import statistics
from collections import Counter, defaultdict
from fractions import Fraction

from . import branch, effects, factorial
from .adapters import checked, evidence, read_json
from .plan import digest, encode, read, require, unique
from .project import Project

TERMS = ("A", "B", "AB")


class UndefinedDirection(ValueError):
    """No common directional hypothesis for this pilot prefix."""


def design(task):
    return task["replication"] if task["kind"] == "replicate" else task["factorial"]


def protocol(task):
    d = design(task)
    recipe = json.loads(task["input"])
    del recipe["config"][d["node"]]
    settings = {k: v for k, v in d.items() if k not in ("seed", "founders", "cohorts")}
    return digest([task["kind"], task["plugin"], recipe, settings])


def founders(task):
    d = design(task)
    groups = d["cohorts"] if "cohorts" in d else {"paired": d["founders"]}
    return {key: digest(c) for group in groups.values() for key, c in group.items()}


def checked_task(project, key):
    with project.transaction() as state:
        task = state.tasks[key]
    require(
        task["kind"] in ("replicate", "factorial")
        and task["state"] in ("completed", "failed")
        and len(task["attempts"]) == 1,
        "expected a terminal replicated or factorial task",
    )
    attempt = task["attempts"][0]
    require("evidence" in attempt, "missing task evidence")
    root = project.root / "attempts" / attempt["id"] / "result"
    report = checked(root, task, attempt)
    require(
        report["design"] == design(task)
        and report["study_sha256"] == task["study"]
        and sorted(r["run_id"] for r in report["runs"])
        == sorted(j["run_id"] for j in task["jobs"]),
        "pilot study or denominator mismatch",
    )
    return task, attempt, root, report


def groups(report):
    if "cohorts" in report:
        return report["cohorts"]
    return {
        "paired": {
            "blocks": report["blocks"],
            "planned": report["planned_pairs"],
            "valid": report["valid_pairs"],
        }
    }


def costs(attempt, root):
    # Reindexing replaces the reports directory. Measure immutable evidence only.
    size = sum((root / p).stat().st_size for p in evidence(root, True))
    elapsed = attempt["finished"] - attempt["started"]
    return {
        "bytes": size,
        "seconds": elapsed / 1e9 if not attempt["recoveries"] and elapsed > 0 else None,
    }


def observed(root, runs, endpoint, paired):
    arms = ("control", "treatment") if paired else ("00", "01", "10", "11")
    traces = {}
    for arm in arms:
        record = runs[arm]
        run = read_json(root / record["artifact"])["runs"][0]
        require(run["run_id"] == record["run_id"], "changed endpoint identity")
        start = endpoint["first"] - run["first"]
        stop = endpoint["last"] - run["first"] + 1
        values = branch.values(run, endpoint["outcome"])[start:stop]
        require(len(values) == stop - start, "incomplete endpoint")
        traces[arm] = values
    series = defaultdict(list)
    for obs in zip(*traces.values()):
        row = {"paired": obs[1] - obs[0]} if paired else effects.contrasts(dict(zip(arms, obs)))[1]
        for k, v in row.items():
            series[k].append(v)
    means = {k: str(sum(v) / len(v)) for k, v in series.items()}
    temporal = {k: float(statistics.variance(v)) if len(v) > 1 else None for k, v in series.items()}
    return means, temporal


def fit(project, keys, roster=None):
    require(
        1 <= len(keys) <= 16 and len(set(keys)) == len(keys), "choose 1 to 16 distinct pilot tasks"
    )
    rows = defaultdict(list)
    patterns = defaultdict(Counter)
    states = Counter(completed=0, failed=0, unstarted=0)
    sources = []
    configs = {}
    checkpoints = set()
    contract = None
    for key in sorted(keys):
        task, attempt, root, report = checked_task(project, key)
        current = protocol(task)
        require(contract in (None, current), "incompatible pilot protocols")
        contract = current
        ids = founders(task)
        require(
            not configs.keys() & ids.keys() and set(configs.values()).isdisjoint(ids.values()),
            "reused pilot founder",
        )
        configs.update(ids)
        if roster is not None:
            d = design(task)
            for cohort in d.get("cohorts", {"paired": d.get("founders")}).values():
                for founder, config in cohort.items():
                    label = (
                        factorial.stratum(config, d["moderator"]) if "moderator" in d else "paired"
                    )
                    roster.setdefault(label, {"planned": [], "valid": []})["planned"].append(
                        founder
                    )
        sources.append(
            {
                "task": key,
                "study": task["study"],
                "implementation": task["implementation"],
                "attempt": attempt["id"],
                "evidence": attempt["evidence"],
                "report": attempt["report_sha256"],
                "founders": len(ids),
                "completed": task["state"] == "completed",
                **costs(attempt, root),
            }
        )
        runs = defaultdict(dict)
        for r in report["runs"]:
            states[r["state"]] += 1
            runs[r["founder"]][r["arm"]] = r
        for phase, g in groups(report).items():
            for b in g["blocks"]:
                key_runs = runs[b["founder"]]
                # A blocked confirmation cohort contributes no observed exposure.
                label = b.get("stratum", "paired")
                failed = sorted(a for a, r in key_runs.items() if r["state"] != "completed")
                patterns[label][",".join(failed) or ("invalid" if b["error"] else "ok")] += 1
                if "restore" in b:
                    state = b["restore"]["sha256"]
                    require(state not in checkpoints, "duplicate pilot checkpoint")
                    checkpoints.add(state)
                if b["error"]:
                    continue
                values, temporal = observed(
                    root, key_runs, design(task)["endpoint"], phase == "paired"
                )
                expected = {"paired": b["difference"]} if phase == "paired" else b["effects"]
                require(values == expected, "inconsistent pilot contrasts")
                if roster is not None:
                    roster[label]["valid"].append(b["founder"])
                rows[label].append({"values": values, "temporal_variance": temporal})
    required = ("paired",) if task["kind"] == "replicate" else ("low", "high")
    strata = {}
    for label in required:
        sample = rows[label]
        stats = {}
        for term in ("paired",) if label == "paired" else TERMS:
            vals = [Fraction(r["values"][term]) for r in sample]
            variances = [r["temporal_variance"][term] for r in sample]
            sd = statistics.stdev(vals) if len(vals) >= 2 else None
            stats[term] = {
                "mean": str(sum(vals) / len(vals)) if vals else None,
                "founder_sd": sd,
                "mean_se": sd / math.sqrt(len(vals)) if sd is not None else None,
                "temporal_rms_sd": math.sqrt(statistics.mean(variances))
                if variances and None not in variances
                else None,
                "measurement_sd": None,
                "range": [str(min(vals)), str(max(vals))] if vals else None,
                "signs": {
                    "negative": sum(x < 0 for x in vals),
                    "zero": vals.count(0),
                    "positive": sum(x > 0 for x in vals),
                },
            }
        attempted = sum(patterns[label].values())
        strata[label] = {
            "attempted": attempted,
            "valid": len(sample),
            "patterns": dict(patterns[label]),
            "statistics": stats,
            "vectors": [r["values"] for r in sample],
        }
    rates = {}
    for metric in ("bytes", "seconds"):
        available = [r for r in sources if r["completed"] and r[metric] is not None]
        rates[metric] = (
            sum(r[metric] for r in available) / sum(r["founders"] for r in available)
            if available
            else None
        )
    warnings = ["Repeated measurements unavailable. Temporal variation includes dynamics."]
    for label, group in strata.items():
        if group["valid"] == group["attempted"]:
            warnings.append(f"{label} has no observed failures. Completion assumes none.")
        for term, stat in group["statistics"].items():
            if group["valid"] and not min(stat["signs"].values()):
                warnings.append(
                    f"{label} {term} resampling cannot generate unobserved signs or ties at zero."
                )
    return {
        "warnings": warnings,
        "method": "pilot.v1",
        "project": str(project.root),
        "protocol": contract,
        "kind": task["kind"],
        "sources": sources,
        "configs": configs,
        "checkpoints": sorted(checkpoints),
        "endpoint": design(task)["endpoint"],
        "states": dict(states),
        "strata": strata,
        "per_founder": rates,
    }


def load(binary, path, task, roster=None):
    receipt = json.loads(read(path), object_pairs_hook=unique)
    require(
        isinstance(receipt, dict)
        and receipt.get("method") == "pilot.v1"
        and isinstance(receipt["sources"], list),
        "invalid calibration receipt",
    )
    source = Project(receipt["project"], binary)
    with source.transaction() as state:
        require(not state.sequence, "use project advance for sequential pilot evidence")
    pilot = fit(source, [s["task"] for s in receipt["sources"]], roster)
    require(digest(pilot) == digest(receipt), "changed calibration receipt")
    require(
        all(s["valid"] >= 2 for s in pilot["strata"].values()),
        "need two usable pilot founders per stratum",
    )
    require(protocol(task) == pilot["protocol"], "pilot protocol mismatch")
    check_disjoint(task, pilot)
    return pilot


def check_disjoint(task, pilot):
    ids = founders(task)
    require(
        not ids.keys() & pilot["configs"].keys()
        and set(ids.values()).isdisjoint(pilot["configs"].values()),
        "pilot and target founders overlap",
    )


def bind(task, receipt):
    body = receipt["body"]
    require(
        digest(body) == receipt["sha256"] and body["method"] == "forecast.v1", "changed forecast"
    )
    require(
        body["study"] == task["study"] and body["implementation"] == task["implementation"],
        "forecast does not match planned study",
    )
    require(len(encode(receipt)) <= 131072, "forecast too large")
    paired = task["kind"] == "replicate"
    terms = ("paired",) if paired else TERMS + tuple(k + "_moderation" for k in TERMS)
    phases = {"paired"} if paired else set(design(task)["cohorts"])
    require(body["term"] in terms and set(body["phases"]) == phases, "invalid forecast design")

    def finite(x):
        return type(x) in (float, int) and math.isfinite(x)

    require(
        finite(body["power"])
        and finite(body["completion"])
        and 0 <= body["power"] <= body["completion"] <= 1,
        "invalid forecast probability",
    )
    for prediction in body["phases"].values():
        lo, hi = prediction["interval"]
        require(
            finite(lo)
            and finite(hi)
            and lo <= hi
            and finite(prediction["mean"])
            and prediction["mean"] != 0,
            "invalid forecast interval",
        )
    for label in ("paired",) if paired else ("low", "high"):
        lo, hi = body["support"][label]
        require(Fraction(lo) <= Fraction(hi), "invalid pilot support")
    for metric in ("bytes", "seconds"):
        value = body["cost"][metric]
        require(value is None or (finite(value) and value >= 0), "invalid forecast cost")
    require(
        isinstance(body["checkpoints"], list) and isinstance(body["configs"], dict),
        "invalid pilot identity",
    )
    if "sensitivity" in body:
        guard = body["sensitivity"]
        require(
            guard["settings"]["method"] == "sensitivity.v1"
            and 0
            < guard["target_power"]
            <= guard["worst_lower"]
            <= guard["assessment"]["lower"]
            <= body["power"],
            "forecast does not meet robust target",
        )
    check_disjoint(task, body)
    task["forecast"] = body


def score(project, key):
    task, attempt, root, report = checked_task(project, key)
    require("forecast" in task, "no forecast frozen at submission")
    forecast = task["forecast"]
    term = forecast["term"]
    predicted = forecast["power"]
    actual = {}
    complete = task["state"] == "completed"
    success = complete
    for phase, g in groups(report).items():
        prediction = forecast["phases"][phase]
        require(
            all(
                b.get("restore", {}).get("sha256") not in forecast["checkpoints"]
                for b in g["blocks"]
            ),
            "pilot checkpoint reused in validation",
        )
        if g["valid"] != g["planned"]:
            actual[phase] = None
            continue
        if phase == "paired":
            test = report["inference"]
            estimate = float(Fraction(test["mean_difference"]))
            passed = Fraction(test["two_sided_p"]) <= Fraction(1, 20)
        else:
            test = g["analysis"]["tests"][term]
            estimate = float(Fraction(test["estimate"]))
            passed = test["reject"]
        success = success and passed and estimate * prediction["mean"] > 0
        lo, hi = prediction["interval"]
        outside = 0
        for block in g["blocks"]:
            lower, upper = map(Fraction, forecast["support"][block.get("stratum", "paired")])
            value = (
                block["difference"]
                if phase == "paired"
                else block["effects"][term.removesuffix("_moderation")]
            )
            outside += int(not lower <= Fraction(value) <= upper)
        actual[phase] = {
            "two_sided_p": test["two_sided_p"],
            "holm_p": test.get("holm_p"),
            "outside_support": outside,
            "estimate": estimate,
            "error": estimate - prediction["mean"],
            "covered": lo <= estimate <= hi,
            "passed": passed,
        }
    cost = costs(attempt, root)
    errors = {
        k: v - forecast["cost"][k] if v is not None and forecast["cost"][k] is not None else None
        for k, v in cost.items()
    }
    return {
        "task": key,
        "forecast": forecast,
        "attempt": attempt["id"],
        "evidence": attempt["evidence"],
        "actual": actual,
        "completed": complete,
        "success": success,
        "brier": (int(success) - predicted) ** 2,
        "completion_brier": (int(complete) - forecast["completion"]) ** 2,
        "cost": cost,
        "cost_error": errors,
    }


def bootstrap(pilot, spec, phase, low, high, *, reference=None, stress="observed"):
    """Resample complete founder vectors, preserving exact ties and factorial covariance."""
    from random import Random

    from .power import can_reject, decision

    rng = Random(digest(["bootstrap.v1", spec["seed"], phase, low, high]))
    if stress != "observed":
        shocks = Random(digest(["stress.v1", spec["seed"], phase, low, high]))
    term = spec["term"]
    labels = [("low", low), ("high", high)] if high else [("paired", low)]
    keys = TERMS if high else ("paired",)
    index = keys.index(term.removesuffix("_moderation"))
    pools = []
    for label, n in labels:
        rows = pilot["strata"][label]["vectors"]
        pools.append(([[Fraction(row[k]) for k in keys] for row in rows], n))
    units = [
        math.lcm(*(row[j].denominator for pool, n in pools for row in pool))
        for j in range(len(keys))
    ]
    draws = [([[int(v * u) for v, u in zip(row, units)] for row in pool], n) for pool, n in pools]

    def contrast(means):
        if term.endswith("_moderation"):
            return means[1] - means[0]
        return sum(v * n for v, (_, n) in zip(means, draws)) / (low + high)

    mean = contrast([Fraction(sum(r[index] for r in pool), len(pool)) for pool, n in draws])
    if reference is not None and (not mean or (mean > 0) != (reference > 0)):
        return 0, False
    if reference is not None and not can_reject(low, high, term):
        return 0, True
    if not mean:
        raise UndefinedDirection("pilot target has zero mean, directional power undefined")
    hits = 0
    estimates = []
    for i in range(spec["trials"]):
        groups = [[rng.choice(pool) for _ in range(n)] for pool, n in draws]
        if stress != "observed":
            multiplier = 0 if stress == "zero" else -1
            for group in groups:
                for j, row in enumerate(group):
                    if shocks.random() < spec["stress_probability"]:
                        group[j] = [v * multiplier for v in row]
        estimate = contrast([Fraction(sum(r[index] for r in g), len(g)) for g in groups])
        if reference is None:
            estimates.append(float(estimate / units[index]))
        columns = list(zip(*(row for g in groups for row in g)))
        if estimate * mean > 0 and decision(columns, high, term):
            hits |= 1 << i
    if reference is not None:
        return hits, True
    estimates.sort()
    q = len(estimates) // 40
    return hits, {"mean": float(mean / units[index]), "interval": [estimates[q], estimates[-1 - q]]}


def completion(pilot, allocation):
    chance = 1
    for low, high in allocation.values():
        for label, n in [("low", low), ("high", high)] if high else [("paired", low)]:
            group = pilot["strata"][label]
            chance *= (group["valid"] / group["attempted"]) ** n
    return chance


def forecast(pilot, result):
    best = result["recommended"]
    prediction = best["scenarios"]["empirical"]
    body = {
        "method": "forecast.v1",
        "study": result["selected_study"],
        "implementation": result["implementation"],
        "pilot_sha256": digest(pilot),
        "configs": pilot["configs"],
        "checkpoints": pilot["checkpoints"],
        "term": result["assumptions"]["term"],
        "seed": result["assumptions"]["seed"],
        "trials": result["assumptions"]["trials"],
        "power": prediction["power"],
        "completion": prediction["completion"],
        "phases": prediction["phases"],
        "support": {
            label: s["statistics"][result["assumptions"]["term"].removesuffix("_moderation")][
                "range"
            ]
            for label, s in pilot["strata"].items()
        },
        "cost": best["cost"]["empirical"],
    }
    if "sequence" in result:
        body["sequence"] = result["sequence"]
    if "sensitivity" in result:
        body["sensitivity"] = {
            "settings": result["sensitivity"],
            "assessment": best["sensitivity"],
            "target_power": result["assumptions"]["target_power"],
            "worst_lower": best["worst_lower"],
            "radius": result["simultaneous_95_radius"],
            "assumptions_sha256": digest(result["assumptions"]),
        }
    return {"body": body, "sha256": digest(body)}
