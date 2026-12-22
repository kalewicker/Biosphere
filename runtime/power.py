"""Prospective design search over a frozen pool of matched founders."""

import json
import math
import random
import tempfile
from bisect import bisect_left, bisect_right
from fractions import Fraction
from itertools import product
from pathlib import Path

from . import calibration, effects, factorial, robust
from .plan import (
    MIB,
    compile_document,
    compile_plan,
    default_disk,
    digest,
    encode,
    integer,
    name,
    read,
    require,
    unique,
)

TERMS = ("A", "B", "AB")
SCALE = 1_000_000


def number(x, low, high):
    require(type(x) in (int, float) and low <= x <= high, "invalid power assumption")
    return x


def validate(spec, paired, empirical=False):
    require(
        isinstance(spec, dict)
        and set(spec) - {"stress_probability"}
        == {"seed", "trials", "target_power", "term", "max_ticks", "scenarios"},
        "invalid power specification",
    )
    if "stress_probability" in spec:
        require(empirical, "stress_probability requires --pilot")
        require(
            0 < number(spec["stress_probability"], 0, 1) < 0.5,
            "expected stress_probability between zero and one half",
        )
    integer(spec["seed"], 0, 2**63 - 1)
    integer(spec["trials"], 64, 8192)
    integer(spec["max_ticks"])
    number(spec["target_power"], 0.000001, 1)
    terms = ("paired",) if paired else TERMS + tuple(k + "_moderation" for k in TERMS)
    require(spec["term"] in terms, "unsupported power term")
    cases = spec["scenarios"]
    require(
        isinstance(cases, dict) and 1 - int(empirical) <= len(cases) <= 4,
        "expected one to four scenarios",
    )
    for label, s in cases.items():
        name(label)
        require(not empirical or label != "empirical", "reserved empirical scenario")
        require(
            isinstance(s, dict)
            and set(s) == {"means", "founder_sd", "measurement_sd", "missing_per_run"},
            "invalid scenario",
        )
        number(s["missing_per_run"], 0, 1)
        for key in ("founder_sd", "measurement_sd"):
            number(s[key], 0, 1e6)
        if paired:
            means = [s["means"]]
        else:
            groups = s["means"]
            require(
                isinstance(groups, dict)
                and set(groups) == {"low", "high"}
                and all(isinstance(v, dict) and set(v) == set(TERMS) for v in groups.values()),
                "expected low and high A, B, AB means",
            )
            means = [x for group in groups.values() for x in group.values()]
        for x in means:
            number(x, -1e6, 1e6)
            require(round(x * SCALE) / SCALE == x, "use at most six decimal places for means")


def sums(values):
    """Subset sums by cardinality for half a block (at most 64 sums)."""
    groups = [[0]]
    for v in values:
        groups.append([])
        for k in range(len(groups) - 1, 0, -1):
            groups[k].extend(x + v for x in groups[k - 1])
    return groups


def tails(values, high):
    """Count exact sign swaps and fixed-size reallocations on integer contrasts."""
    n = len(values)
    total = sum(values)
    left = sums(values[: n // 2])
    right = sums(values[n // 2 :])
    ordered = sorted(x for group in right for x in group)
    sign = Fraction(1)
    if total:
        # Flipping subset S gives total - 2*sum(S). Complementary tails are equal.
        cutoff = min(0, total)
        count = sum(bisect_right(ordered, cutoff - x) for group in left for x in group)
        sign = Fraction(2 * count, 2**n)
    if not high:
        return sign, None
    gap = abs(n * sum(values[-high:]) - high * total)
    if not gap:
        return sign, Fraction(1)
    lower = (high * total - gap) // n
    upper = (high * total + gap + n - 1) // n
    extreme = 0
    for k, group in enumerate(left):
        if 0 <= high - k < len(right):
            other = sorted(right[high - k])
            for x in group:
                extreme += (
                    bisect_right(other, lower - x) + len(other) - bisect_left(other, upper - x)
                )
    return sign, Fraction(extreme, math.comb(n, high))


def decision(columns, high, term):
    if term == "paired":
        return tails(columns[0], 0)[0] <= Fraction(1, 20)
    tests = {}
    for key, values in zip(TERMS, columns):
        sign, gap = tails(values, high)
        tests[key] = {"two_sided_p": sign}
        tests[key + "_moderation"] = {"two_sided_p": gap}
    effects.holm(tests)
    return tests[term]["reject"]


def model(s, low, high, term):
    # Independent cell-mean noise projects orthogonally onto the three contrasts.
    if term == "paired":
        means = [[s["means"]] * low]
        factors = [math.sqrt(2)]
        effect = s["means"]
    else:
        means = [[s["means"]["low"][k]] * low + [s["means"]["high"][k]] * high for k in TERMS]
        factors = [1, 1, 2]
        target = means[TERMS.index(term.removesuffix("_moderation"))]
        effect = (
            target[-1] - target[0]
            if term.endswith("_moderation")
            else math.fsum(target) / (low + high)
        )
    require(abs(effect) >= 0.00000001, "target effect must be nonzero in every allocation")
    return effect, [
        (m, math.hypot(s["founder_sd"], factor * s["measurement_sd"]))
        for m, factor in zip(means, factors)
    ]


def can_reject(low, high, term):
    """Necessary discrete resolution for paired rejection or the first Holm step."""
    n = low + high
    possible = 2**n >= 40
    if high:
        gap_min = Fraction(2 if low == high else 1, math.comb(n, high))
        possible = min(Fraction(2, 2**n), gap_min) <= Fraction(1, 120)
        if term.endswith("_moderation") and gap_min > Fraction(1, 20):
            possible = False
    return possible


def simulate(spec, s, phase, low, high):
    """A bit per trial for rejection in the prespecified direction."""
    term = spec["term"]
    effect, parameters = model(s, low, high, term)
    n = low + high
    no_noise = not (s["founder_sd"] or s["measurement_sd"])
    if not can_reject(low, high, term):
        return 0, True
    rng = random.Random(digest(["power.v1", spec["seed"], phase, low, high]))
    successes = 0
    for trial in range(1 if no_noise else spec["trials"]):
        columns = [
            [round((v + sd * rng.gauss(0, 1)) * SCALE) for v in means] for means, sd in parameters
        ]
        values = columns[0] if not high else columns[TERMS.index(term.removesuffix("_moderation"))]
        estimate = sum(values)
        if term.endswith("_moderation"):
            estimate = n * sum(values[-high:]) - high * estimate
        if estimate * effect > 0 and decision(columns, high, term):
            successes |= 1 << trial
    if no_noise and successes:
        successes = (1 << spec["trials"]) - 1
    return successes, no_noise


def allocations(design, term):
    if term == "paired":
        return {"paired": [(i, 0) for i in range(2, len(design["founders"]) + 1)]}
    choices = {}
    for phase, group in design["cohorts"].items():
        h = sum(factorial.stratum(c, design["moderator"]) == "high" for c in group.values())
        low = len(group) - h
        # Preserve the estimand for marginal effects. For moderation both
        # stratum means enter with fixed weights irrespective of allocation.
        choices[phase] = [
            (i, j)
            for i in range(2, low + 1)
            for j in range(2, h + 1)
            if term.endswith("_moderation") or i * h == j * low
        ]
    return choices


def subset(design, allocation):
    def take(group, phase, n):
        order = sorted(group, key=lambda k: digest(["sample.v1", design["seed"], phase, k]))
        return {k: group[k] for k in order[:n]}

    if "paired" in allocation:
        return dict(
            design, founders=take(design["founders"], "paired", allocation["paired"]["founders"])
        )
    cohorts = {}
    for phase, group in design["cohorts"].items():
        cohorts[phase] = {}
        for label, count in allocation[phase].items():
            pool = {
                k: c for k, c in group.items() if factorial.stratum(c, design["moderator"]) == label
            }
            cohorts[phase].update(take(pool, phase, count))
    return dict(design, cohorts=cohorts)


def cost(task, item, limits, allocation, max_ticks):
    paired = "paired" in allocation
    n = sum(sum(pair) for pair in allocation.values())
    runs = n * (4 if paired else 6)
    stop = task["plugin"]["stop"]
    ticks = n * stop + (runs - n) * (stop - task["step"])
    storage = task["storage"]
    projected = storage["projected_bytes"] * runs // storage["runs"]
    disk = item.get("disk_mib", default_disk(projected))
    blocked = []
    if ticks > max_ticks:
        blocked.append("max_ticks")
    if disk > limits["disk_mib"] or disk < max(16, 2 + (projected + MIB - 1) // MIB):
        blocked.append("disk_mib")
    if task["host_mib"] > limits["host_mib"]:
        blocked.append("host_mib")
    # Mirror execute_one's strict per-writer checkpoint protection test.
    period = task["plugin"]["checkpoint_every"]
    required = (1 + math.ceil(stop / period)) * task["plugin"]["segment_bytes"]
    if required * 100 >= disk * MIB // runs * limits.get("protect_percent", 85):
        blocked.append("writer_limit")
    return {
        "founders": n,
        "runs": runs,
        "ticks": ticks,
        "host_mib": task["host_mib"],
        "disk_mib": disk,
        "projected_bytes": projected,
        "blocked": blocked,
    }


def search(task, item, limits, spec, pilot=None, sensitivity=None):
    design = task.get("replication", task.get("factorial"))
    choices = allocations(design, spec["term"])
    grid = [dict(zip(choices, x)) for x in product(*choices.values())]
    cases = dict(spec["scenarios"])
    if pilot:
        cases["empirical"] = None
    trials = spec["trials"]
    # A union bound over the whole search remains valid with shared random draws.
    count = len(cases)
    alpha = 0.05
    if sensitivity:
        count += sensitivity.comparisons - 1
        alpha = sensitivity.summary["simulation_alpha"]
    radius = math.sqrt(math.log(2 * len(grid) * count / alpha) / (2 * trials))
    for scenario in spec["scenarios"].values():
        directions = [
            model(scenario, *pairs[-1], spec["term"])[0] > 0 for pairs in choices.values()
        ]
        require(len(set(directions)) == 1, "inconsistent target direction across cohorts")
    cache = {}
    rows = []
    for allocation in grid:
        price = cost(task, item, limits, allocation, spec["max_ticks"])
        if pilot:
            price["empirical"] = {
                k: v * price["founders"] if v is not None else None
                for k, v in pilot["per_founder"].items()
            }
        details = {}
        for label, s in cases.items():
            hits = (1 << trials) - 1
            exact = True
            predictions = {}
            for phase, (low, high) in allocation.items():
                key = (label, phase, low, high)
                if key not in cache:
                    cache[key] = (
                        simulate(spec, s, phase, low, high)
                        if s
                        else calibration.bootstrap(pilot, spec, phase, low, high)
                    )
                if s:
                    mask, fixed = cache[key]
                else:
                    mask, predictions[phase] = cache[key]
                    fixed = False
                hits &= mask
                exact &= fixed
                if fixed and not mask:
                    exact = True
                    break
            conditional = hits.bit_count() / trials
            if predictions and len({p["mean"] > 0 for p in predictions.values()}) != 1:
                raise calibration.UndefinedDirection("inconsistent pilot direction across cohorts")
            complete = (
                (1 - s["missing_per_run"]) ** price["runs"]
                if s
                else calibration.completion(pilot, allocation)
            )
            error = 0 if exact else radius
            lower_bound = max(0, conditional - error) * complete
            details[label] = {
                "meets_target": lower_bound >= spec["target_power"],
                "conditional_power": conditional,
                "completion": complete,
                "power": conditional * complete,
                "lower": lower_bound,
                "upper": min(1, conditional + error) * complete,
                "exact_conditional": exact,
            }
            if predictions:
                details[label]["phases"] = predictions
        lower = min(row["lower"] for row in details.values())
        if sensitivity:
            assessment = sensitivity.assess(allocation, details["empirical"], radius)
            lower = min(lower, assessment["lower"])
        rows.append(
            {
                "allocation": allocation,
                "cost": price,
                "scenarios": details,
                "worst_lower": lower,
                "qualifies": not price["blocked"] and lower >= spec["target_power"],
            }
        )
        if sensitivity:
            rows[-1]["sensitivity"] = assessment
    eligible = [r for r in rows if r["qualifies"]]
    best = min(
        eligible,
        key=lambda r: (
            r["cost"]["ticks"],
            r["cost"]["disk_mib"],
            -r["worst_lower"],
            encode(r["allocation"]),
        ),
        default=None,
    )
    for row in rows:
        row["allocation"] = {
            phase: ({"founders": low} if phase == "paired" else {"low": low, "high": high})
            for phase, (low, high) in row["allocation"].items()
        }
    return {
        "simultaneous_95_radius": radius,
        "candidates": rows,
        "recommended": best,
        "feasible_count": sum(not row["cost"]["blocked"] for row in rows),
        "qualifying_count": len(eligible),
    }


def prepare(binary, manifest, assumptions, empirical):
    path = Path(manifest).resolve()
    doc = json.loads(read(path), object_pairs_hook=unique)
    spec = json.loads(read(assumptions), object_pairs_hook=unique)
    require(
        isinstance(doc, dict) and isinstance(doc.get("tasks"), list) and len(doc["tasks"]) == 1,
        "expected a single paired or factorial task",
    )
    item = doc["tasks"][0]
    require(
        isinstance(item, dict) and item.get("kind") in ("replicate", "factorial"),
        "expected replicate or factorial",
    )
    paired = item["kind"] == "replicate"
    validate(spec, paired, empirical)
    limits = doc["limits"]
    # Validate all potential founders even when the full pool cannot fit.
    # Only the selected design is compiled for admission under the actual limits.
    for k in ("host_mib", "disk_mib"):
        integer(limits[k])
    pool_item = dict(item)
    if "disk_mib" in pool_item:
        integer(pool_item.pop("disk_mib"), 16)
    pool = dict(doc, tasks=[pool_item], limits=dict(limits, disk_mib=2**31 - 1, host_mib=2**31 - 1))
    task = compile_document(path, binary, pool)["tasks"][0]
    return path, doc, spec, task


def optimize(binary, manifest, assumptions, export=None, pilot_path=None):
    inputs = prepare(binary, manifest, assumptions, pilot_path is not None)
    _, _, spec, task = inputs
    roster = {} if "stress_probability" in spec else None
    pilot = calibration.load(binary, pilot_path, task, roster) if pilot_path else None
    result, files = evaluate(binary, inputs, pilot, roster)
    if export is not None:
        write_export(export, result, files)
    return result


def evaluate(binary, inputs, pilot, roster, sequence=None):
    path, doc, spec, task = inputs
    limits = doc["limits"]
    item = doc["tasks"][0]
    paired = item["kind"] == "replicate"
    looks = sequence.get("review_bound", sequence["max_looks"]) if sequence else 1
    sensitivity = robust.Sensitivity(pilot, roster, spec, looks) if roster is not None else None
    result = search(task, item, limits, spec, pilot, sensitivity)
    if sequence:
        result["sequence"] = sequence
    if sensitivity:
        result["sensitivity"] = sensitivity.summary
    if pilot:
        result["pilot_sha256"] = digest(pilot)
        result["pilot_sources"] = pilot["sources"]
        result["warnings"] = pilot["warnings"]
    result.update(
        method="power.v1",
        assumptions=spec,
        limits=limits,
        pool_study=task["study"],
        implementation=task["implementation"],
        manifest_sha256=digest(doc),
    )
    files = {}
    best = result["recommended"]
    pool_design = task["replication" if paired else "factorial"]
    result["endpoint"] = pool_design["endpoint"]
    if best:
        design = subset(pool_design, best["allocation"])
        result["design"] = design
        # Rebase provider references, but freeze the exact recipe and design bytes.
        selected = dict(
            doc,
            extensions=[str((path.parent / p).resolve()) for p in doc.get("extensions", [])],
            tasks=[dict(item, plan="design.json", recipe="recipe.json")],
        )
        files = {
            "project.json": json.dumps(selected, indent=2) + "\n",
            "design.json": json.dumps(design, indent=2) + "\n",
            "recipe.json": task["input"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            for filename, data in files.items():
                (Path(tmp) / filename).write_text(data)
            verified = compile_plan(Path(tmp) / "project.json", binary)["tasks"][0]
        require(
            verified["implementation"] == task["implementation"]
            and verified["plugin"] == task["plugin"]
            and verified["disk_mib"] == best["cost"]["disk_mib"]
            and verified["storage"]["projected_bytes"] == best["cost"]["projected_bytes"]
            and len(verified["jobs"]) == best["cost"]["runs"],
            "selected design changed during sizing",
        )
        result["selected_study"] = verified["study"]
        if pilot:
            receipt = calibration.forecast(pilot, result)
            result["forecast"] = receipt
            selected["tasks"][0]["forecast"] = receipt
            files["project.json"] = json.dumps(selected, indent=2) + "\n"
            calibration.bind(verified, receipt)
    return result, files


def write_export(export, result, files):
    folder = Path(export)
    folder.mkdir(parents=True, exist_ok=False)
    for filename, data in files.items():
        (folder / filename).write_text(data)
    (folder / "power.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
