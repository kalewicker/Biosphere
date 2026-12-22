"""Exact founder contrasts, prespecified subgroup comparisons and Holm adjustment."""

from fractions import Fraction
from itertools import combinations

from .replication import inference


def contrasts(values):
    a0 = values["10"] - values["00"]
    a1 = values["11"] - values["01"]
    b0 = values["01"] - values["00"]
    b1 = values["11"] - values["10"]
    simple = {"A_at_B0": a0, "A_at_B1": a1, "B_at_A0": b0, "B_at_A1": b1}
    return simple, {"A": Fraction(a0 + a1, 2), "B": Fraction(b0 + b1, 2), "AB": a1 - a0}


def holm(tests):
    floor = Fraction(0)
    for rank, key in enumerate(sorted(tests, key=lambda k: Fraction(tests[k]["two_sided_p"]))):
        test = tests[key]
        floor = max(floor, min(Fraction(1), Fraction(test["two_sided_p"]) * (len(tests) - rank)))
        test["holm_p"] = str(floor)
        test["reject"] = floor <= Fraction(1, 20)


def subgroup(values, high):
    """Enumerate all reallocations at the original stratum sizes, retaining ties."""
    n = len(values)
    k = sum(high)
    total = sum(values)
    observed = sum(v for v, h in zip(values, high) if h)
    low_mean = (total - observed) / (n - k)
    high_mean = observed / k
    gap = high_mean - low_mean
    extreme = 0
    assignments = 0
    for subset in combinations(values, k):
        subtotal = sum(subset)
        extreme += abs(subtotal / k - (total - subtotal) / (n - k)) >= abs(gap)
        assignments += 1
    return {
        "method": "fixed_size_label_permutation",
        "low": str(low_mean),
        "high": str(high_mean),
        "estimate": str(gap),
        "assignments": assignments,
        "extreme": extreme,
        "two_sided_p": str(Fraction(extreme, assignments)),
    }


def analyze(blocks):
    high = [b["stratum"] == "high" for b in blocks]
    tests = {}
    for key in ("A", "B", "AB"):
        values = [Fraction(b["effects"][key]) for b in blocks]
        test = inference(values)
        test["method"] = "founder_sign_flip"
        test["estimate"] = test.pop("mean_difference")
        test["range"] = [str(min(values)), str(max(values))]
        test["signs"] = {
            "negative": sum(v < 0 for v in values),
            "zero": values.count(0),
            "positive": sum(v > 0 for v in values),
        }
        tests[key] = test
        tests[key + "_moderation"] = subgroup(values, high)
    holm(tests)
    return {
        "adjustment": "Holm",
        "alpha": "1/20",
        "low_n": len(high) - sum(high),
        "high_n": sum(high),
        "tests": tests,
    }


def confirmed(discovery, confirmation):
    return [
        key
        for key, d in discovery["tests"].items()
        if d["reject"]
        and confirmation["tests"][key]["reject"]
        and Fraction(d["estimate"]) * Fraction(confirmation["tests"][key]["estimate"]) > 0
    ]
