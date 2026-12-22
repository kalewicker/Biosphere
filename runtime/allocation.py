"""One-batch expected value of sample information for a registered pilot menu."""

import math
from collections import Counter
from fractions import Fraction
from functools import cache
from itertools import combinations

from . import robust
from .plan import integer, require


def validate(policy):
    require(
        isinstance(policy, dict)
        and set(policy) - {"measurements"} == {"effect_scale", "effect_weight", "tick_price"},
        "invalid allocation policy",
    )
    if "measurements" in policy:
        reads = policy["measurements"]
        require(
            isinstance(reads, dict)
            and set(reads) == {"founder_sd", "arm_sd", "ticks_per_read", "max_reads"},
            "invalid measurement assumptions",
        )
        integer(reads["ticks_per_read"])
        integer(reads["max_reads"], 2, 64)
        for key in ("founder_sd", "arm_sd"):
            require(
                type(reads[key]) in (int, float) and 0 <= reads[key] <= 1e12,
                "invalid standard deviation",
            )
        require(max(reads["founder_sd"], reads["arm_sd"]) >= 1e-12, "positive variance required")
    for key in set(policy) - {"measurements"}:
        x = policy[key]
        require(type(x) in (float, int) and 0 <= x <= 1e12, "invalid allocation parameter")
    require(
        policy["effect_weight"] <= 1 and policy["effect_scale"] >= 1e-12,
        "invalid effect weight or scale",
    )


def predictive(a, b, n):
    """Beta-binomial probabilities for valid blocks in n attempted founders."""
    denominator = math.comb(a + b + n - 1, n)
    return [
        math.comb(a + k - 1, k) * math.comb(b + n - k - 1, n - k) / denominator
        for k in range(n + 1)
    ]


def variance(a, b):
    return a * b / ((a + b) ** 2 * (a + b + 1))


def posterior(group, term, scale):
    # Independent Beta(1,1) completion and a mass-two Dirichlet process
    # for the normalized valid contrast with base mean 0 and variance 1.
    values = [float(Fraction(row[term])) / scale for row in group["vectors"]]
    n = len(values)
    mass = n + 2
    mean = math.fsum(values) / mass
    spread = (2 * (1 + mean**2) + math.fsum((x - mean) ** 2 for x in values)) / mass
    a, b = 1 + n, 1 + group["attempted"] - n
    return {
        "a": a,
        "b": b,
        "mass": mass,
        "completion_mean": a / (a + b),
        "completion_variance": variance(a, b),
        "normalized_mean": mean,
        "mean_variance": spread / (mass + 1),
    }


def effect_gain(a, b, mass, n):
    return math.fsum(prob * k / (mass + k) for k, prob in enumerate(predictive(a, b, n)))


def value(models, batch, policy):
    """Expected reduction in weighted squared error, including blocked confirmation."""
    discovery = batch["discovery"]
    gate = math.prod(
        predictive(m["a"], m["b"], discovery[label])[-1] for label, m in models.items()
    )
    parts = {}
    for label, m in models.items():
        a, b, mass = m["a"], m["b"], m["mass"]
        d = discovery[label]
        c = batch["counts"][label] - d
        completion = m["completion_variance"] * d / (a + b + d)
        effect = m["mean_variance"] * effect_gain(a, b, mass, d)
        # Confirmation runs only after every discovery block is valid.
        if c:
            completion += gate * variance(a + d, b) * c / (a + b + d + c)
            effect += (
                gate * m["mean_variance"] * mass / (mass + d) * effect_gain(a + d, b, mass + d, c)
            )
        w = policy["effect_weight"]
        parts[label] = {
            "completion_gain": completion,
            "effect_gain": effect,
            "expected_valid": d * a / (a + b) + gate * c * (a + d) / (a + b + d),
            "gain": (1 - w) * completion + w * effect,
        }
    gain = math.fsum(p["gain"] for p in parts.values()) / len(parts)
    price = batch["ticks"] * policy["tick_price"]
    return {
        "strata": parts,
        "confirmation_probability": gate if "paired" not in models else None,
        "evsi": gain,
        "per_tick": gain / batch["ticks"],
        "price": price,
        "net": gain - price,
    }


def measurement_options(reg, batch, score, remaining):
    """Hypothetical independent arm readings. Never change the executed study."""
    assumptions = reg["allocation"]["measurements"]
    term = reg["assumptions"]["term"].removesuffix("_moderation")
    arms = 2 if term == "paired" else 4
    noise = {"paired": 2, "A": 1, "B": 1, "AB": 4}[term] * assumptions["arm_sd"] ** 2
    expected = math.fsum(row["expected_valid"] for row in score["strata"].values())
    rows = []
    for reads in range(1, assumptions["max_reads"] + 1):
        ticks = (
            batch["ticks"]
            + (reads - 1) * arms * sum(batch["counts"].values()) * assumptions["ticks_per_read"]
        )
        if ticks > remaining:
            break
        variance = assumptions["founder_sd"] ** 2 + noise / reads
        rows.append(
            {
                "reads": reads,
                "ticks": ticks,
                "contrast_variance": variance,
                "expected_precision_per_tick": expected / variance / ticks,
            }
        )
    return {
        "hypothetical": True,
        "options": rows,
        "best": max(rows, key=lambda r: r["expected_precision_per_tick"], default=None),
    }


def affordable(reg, selected=()):
    """Every nonempty affordable superset with at least one more batch."""
    done = set(selected)
    rest = [b for b in reg["batches"] if b["task"] not in done]
    used = [b for b in reg["batches"] if b["task"] in done]
    ticks = reg["max_pilot_ticks"] - sum(b["ticks"] for b in used)
    disk = reg["limits"]["disk_mib"] - sum(b["disk_mib"] for b in used)
    for n in range(1, len(rest) + 1):
        for subset in combinations(rest, n):
            if (
                sum(b["ticks"] for b in subset) <= ticks
                and sum(b["disk_mib"] for b in subset) <= disk
            ):
                yield subset


def register(reg, policy):
    validate(policy)
    sizes = Counter(map(len, affordable(reg)))
    require(sizes, "no affordable pilot batch")
    reg.update(
        method="allocation.v1",
        allocation=policy,
        review_bound=sum(sizes.values()),
        max_looks=max(sizes),
    )


def decide(reg, keys, losses, pilot=None, success=False):
    chosen = [b for b in reg["batches"] if b["task"] in keys]
    ticks = sum(b["ticks"] for b in chosen)
    disk = sum(b["disk_mib"] for b in chosen)
    result = {
        "look": len(keys),
        "charged_ticks": ticks,
        "charged_disk_mib": disk,
        "losses": losses,
        "next_task": None,
        "decision": "success" if success else "unresolved",
    }
    if success:
        return result
    labels = sorted(reg["batches"][0]["counts"])
    policy = reg["allocation"]
    term = reg["assumptions"]["term"].removesuffix("_moderation")
    models = {
        label: posterior(
            pilot["strata"][label] if pilot else {"attempted": 0, "vectors": []},
            term,
            policy["effect_scale"],
        )
        for label in labels
    }
    alpha = 0.025 / reg["review_bound"] / len(labels)
    current = {k: sum(b["counts"][k] for b in chosen) for k in labels}

    @cache
    def ceiling(low, high):
        label = "paired" if not high else "low"
        p = robust.completion_floor(low - losses.get(label, 0), low, alpha)
        q = robust.completion_floor(high - losses.get("high", 0), high, alpha) if high else 1
        return max((p**lo * q**hi for lo, hi in reg["eligible_sizes"]), default=0)

    # Exclude choices which leave no affordable path to admission, even
    # with perfect remaining completion and conditional power.
    best = {}
    for subset in affordable(reg, keys):
        totals = {k: current[k] + sum(b["counts"][k] for b in subset) for k in labels}
        limit = ceiling(totals.get("paired", totals.get("low")), totals.get("high", 0))
        for batch in subset:
            task = batch["task"]
            best[task] = max(best.get(task, 0), limit)
    rows = []
    for batch in reg["batches"]:
        task = batch["task"]
        if task in keys:
            continue
        blocked = []
        if ticks + batch["ticks"] > reg["max_pilot_ticks"]:
            blocked.append("ticks")
        if disk + batch["disk_mib"] > reg["limits"]["disk_mib"]:
            blocked.append("disk")
        if task in best and best[task] + 1e-14 < reg["target_power"]:
            blocked.append("futility")
        rows.append(
            {
                "task": task,
                "ticks": batch["ticks"],
                "disk_mib": batch["disk_mib"],
                "blocked": blocked,
                "ceiling": best.get(task),
                **value(models, batch, policy),
            }
        )
        if "measurements" in policy:
            rows[-1]["measurements"] = measurement_options(
                reg, batch, rows[-1], reg["max_pilot_ticks"] - ticks
            )
    rows.sort(key=lambda r: (bool(r["blocked"]), -r["net"], r["ticks"], r["disk_mib"], r["task"]))
    result.update(posterior=models, candidates=rows)
    if not best:
        return result
    if rows[0]["blocked"]:
        result["decision"] = "futility"
    elif rows[0]["net"] <= 0:
        result["decision"] = "low_value"
    else:
        result.update(decision="continue", next_task=rows[0]["task"])
    return result
