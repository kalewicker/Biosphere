"""Structural censuses and comparisons. No simulator imports or random sampling."""
from collections import Counter
import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(x):
    return type(x) is int or (type(x) is float and math.isfinite(x))


def normalize(series):
    """Expand omitted clock times and align sparse *complete* counts to the dictionary."""
    names = series["types"]
    require(isinstance(names, dict) and names and all(
        isinstance(k, str) and k and isinstance(v, str) and v for k, v in names.items()),
        "expected a structural type dictionary")
    for key in ("run", "producer", "vocabulary_version", "clock"):
        require(isinstance(series[key], str) and series[key], f"missing {key}")
    every = series.get("every", 1)
    require(type(every) is int and every > 0, "invalid sampling cadence")
    samples = series["samples"]
    require(isinstance(samples, list) and samples, "no declared observations")
    index = {}
    for sample in samples:
        t = sample["time"]
        require(type(t) is int and t >= 0 and t not in index, "invalid or duplicate time")
        index[t] = sample
    start, end = min(index), max(index)
    require(all((t-start) % every == 0 for t in index), "off-clock sample")
    require(((end-start)//every+1)*len(names) <= 1_000_000, "observation table too large")
    rows, context = [], []
    for t in range(start, end+1, every):
        sample = index.get(t, {"time": t})
        counts = sample.get("counts")
        if "objects" in sample:
            require("counts" not in sample, "choose objects or counts")
            objects = sample["objects"]
            require(len({o["id"] for o in objects}) == len(objects), "duplicate object ID")
            counts = Counter(o["type_id"] for o in objects)
        coverage = sample.get("coverage", 1 if counts is not None else None)
        status = "valid"
        if counts is None or sample.get("valid", True) is not True:
            status = "missing"
        elif sample.get("vocabulary_version", series["vocabulary_version"]) != series["vocabulary_version"]:
            status = "unsupported"
        elif not number(coverage) or not 0 <= coverage <= 1:
            status = "invalid_numeric"
        elif coverage < 1:
            status = "incomplete"
        elif not isinstance(counts, dict) or not counts.keys() <= names.keys():
            status = "unsupported"
        elif any(type(n) is not int or not 0 <= n <= 2**32-1 for n in counts.values()):
            status = "invalid_numeric"
        elif "total" in sample and (type(sample["total"]) is not int or sample["total"] != sum(counts.values())):
            status = "invalid_numeric"
        if status == "valid" and sum(counts.values()) > 2**32-1:
            status = "invalid_numeric"
        valid = status == "valid"
        total = sum(counts.values()) if valid else None
        for name in sorted(names):
            rows.append(dict(run=series["run"], time=t, vocabulary_version=series["vocabulary_version"],
                             type_id=name, count=counts.get(name, 0) if valid else None,
                             total=total, coverage=coverage if number(coverage) else None, valid=valid, status=status))
        context.append({k: v for k, v in sample.items()
                        if k not in ("counts", "objects", "coverage", "valid", "total")})
    return dict(series, every=every, samples=context), rows


def metric(value=None, status="valid"):
    return dict(value=value, status=status)


def rarefied(counts, total, size):
    """Expected richness of a uniform sample without replacement, no RNG consumed."""
    def included(n):
        if n > total-size:
            return 1.
        # Choose the shorter equivalent product for the hypergeometric zero probability.
        a, b = sorted((size, n))
        # When exp(-a*b/total) is below half an ulp at one, inclusion rounds to one.
        if a*b >= 38*total:
            return 1.
        log_absent = math.fsum(math.log1p(-b/(total-i)) for i in range(a))
        return -math.expm1(log_absent)
    return math.fsum(included(n) for n in counts if n)


def jsd(p, q):
    def term(a, b):
        return a * math.log(2*a/(a+b)) if a else 0.
    return max(0., math.fsum((term(a, b)+term(b, a))/2 for a, b in zip(p, q, strict=True)))


def measure(rows, samples, survival):
    """Compare adjacent scheduled times only. The initial census is the novelty baseline."""
    require(type(survival) is int and survival >= 1, "invalid survival window")
    size = min((row["total"] for row in rows if row["total"]), default=None)
    width = len(rows)//len(samples)
    result, previous, seen, waiting = [], None, set(), {}
    continuous = True
    for i, sample in enumerate(samples):
        group = rows[i*width:(i+1)*width]
        status, total = group[0]["status"], group[0]["total"]
        present = {r["type_id"] for r in group if r["count"]}
        valid = status == "valid"
        undefined = "empty" if total == 0 else status
        counts = [row["count"] for row in group]
        proportions = [n/total for n in counts] if total else None
        entropy = -math.fsum(p*math.log(p) for p in proportions if p) if total else None
        if not valid:
            continuous = False
            waiting.clear()
        new = sorted(present-seen) if i and continuous else []
        seen.update(present)
        waiting.update({key: i for key in new})
        waiting = {key: first for key, first in waiting.items() if key in present}
        retained = sorted(k for k, first in waiting.items() if i-first >= survival)
        for key in retained:
            del waiting[key]
        novelty = metric(dict(new=new, pending=sorted(waiting), retained=retained)) if continuous else metric(
            None, status if not valid else "incomplete_history")
        if not total:
            divergence = metric(None, undefined)
        elif previous is None:
            divergence = metric(None, "missing_baseline" if i else "insufficient_window")
        else:
            divergence = metric(jsd(previous, proportions))
        result.append(dict(time=sample["time"], total=metric(total, status),
                           richness=metric(len(present) if valid else None, status),
                           proportions=metric(proportions, undefined),
                           effective_diversity=metric(math.exp(entropy) if total else None, undefined),
                           equal_sample_richness=metric(rarefied(counts, total, size) if total else None,
                                                        undefined),
                           js_divergence=divergence, novelty=novelty))
        previous = proportions
    return result, size
