"""MET06. Strict persistence of first-observed structural classes in complete censuses."""

from collections import Counter

from .histograms import normalize, require
from .information import shuffle


def codebook(series, radius):
    """Freeze representatives from the declared dictionary before reading observations."""
    types = series["types"]
    if "descriptors" not in series:
        require(radius == 0, "positive radius requires descriptors")
        return {key: key for key in types}
    points = series["descriptors"]
    require(
        isinstance(points, dict) and points.keys() == types.keys() and 0 < len(points) <= 512,
        "expected one vector per type",
    )
    vectors = {}
    for key, point in points.items():
        require(
            isinstance(point, list)
            and 1 <= len(point) <= 16
            and all(type(x) is int and abs(x) <= 2**31 for x in point),
            "invalid descriptor",
        )
        vectors[key] = tuple(point)
    require(len({len(p) for p in vectors.values()}) == 1, "incompatible descriptor dimensions")

    def distance(left, right):
        return sum(abs(x - y) for x, y in zip(vectors[left], vectors[right], strict=True))

    representatives = []
    for key in sorted(types, key=lambda k: (vectors[k], k)):
        if all(distance(key, other) > radius for other in representatives):
            representatives.append(key)
    return {
        key: min(representatives, key=lambda other: (distance(key, other), vectors[other]))
        for key in vectors
    }


def census(series, classes):
    require(series.get("structural_types", True) is True, "structural classes required")
    meta, rows = normalize(series)
    width = len(classes)
    windows = []
    for i, sample in enumerate(meta["samples"]):
        group = rows[i * width : (i + 1) * width]
        status = group[0]["status"]
        counts = Counter()
        for row in group:
            if row["count"]:
                counts[classes[row["type_id"]]] += row["count"]
        windows.append(
            {
                "time": sample["time"],
                "status": status,
                "population": group[0]["total"],
                "counts": dict(sorted(counts.items())) if status == "valid" else None,
            }
        )
    return windows


def ledger(windows, h):
    """A first observed absence decides failure. A later gap cannot undo that decision."""
    births = []
    waiting = {}
    returns = []
    seen = set()
    absent = set()
    gap = None
    for i, row in enumerate(windows):
        t = row["time"]
        if row["counts"] is None:
            if gap is None:
                gap = t
            for event in waiting.values():
                event.update(status="unassessable", decision=t, reason="follow_up_gap")
            waiting.clear()
            continue
        present = set(row["counts"])
        for key in sorted(absent & present):
            returns.append({"class": key, "time": t})
        absent = seen - present
        for key in list(waiting):
            event = waiting[key]
            if key not in present:
                event.update(status="failed", decision=t)
            elif i == event["ordinal"] + h:
                event.update(status="confirmed", decision=t)
            else:
                continue
            del waiting[key]
        if i:
            for key in sorted(present - seen):
                event = {
                    "class": key,
                    "ordinal": i,
                    "time": t,
                    "decision": None,
                    "status": "pending",
                }
                if gap is None:
                    waiting[key] = event
                else:
                    event.update(status="unassessable", decision=t, reason="incomplete_history")
                births.append(event)
        seen.update(present)
    totals = Counter(b["status"] for b in births)
    return {
        "initial": sorted(windows[0]["counts"]) if windows[0]["counts"] is not None else None,
        "births": births,
        "recurrences": returns,
        "first_gap": gap,
        "totals": {k: totals[k] for k in ("confirmed", "failed", "pending", "unassessable")},
    }


def null_windows(windows, seed, end):
    # Keep the baseline fixed. Labels never cross a gap or enter from an unknown history.
    cohort = windows[1:end]
    require(sum(w["population"] for w in cohort) <= 250000, "shuffled label budget exceeded")
    labels = [key for w in cohort for key, n in w["counts"].items() for _ in range(n)]
    labels = shuffle(labels, seed, "innovation.v1")
    result = list(windows)
    at = 0
    for i, row in enumerate(cohort, 1):
        stop = at + row["population"]
        result[i] = {**row, "counts": dict(sorted(Counter(labels[at:stop]).items()))}
        at = stop
    return result


def rate(events, eligible, missing_reason):
    count = sum(b["status"] == "confirmed" and b["ordinal"] in eligible for b in events["births"])
    return {
        "confirmed": count,
        "exposure": len(eligible),
        "per_window": count / len(eligible) if eligible else None,
        "status": "valid" if eligible else missing_reason,
    }


def analyze(series, *, survival, seed, radius=0):
    require(type(survival) is int and 1 <= survival <= 65536, "invalid survival interval")
    require(
        type(seed) is int and 0 <= seed < 2**64 and type(radius) is int and radius >= 0,
        "invalid seed or radius",
    )
    require(
        isinstance(series, list)
        and 1 <= len(series) <= 128
        and all(isinstance(s, dict) for s in series)
        and len({s["run"] for s in series}) == len(series),
        "expected distinct series",
    )
    first = series[0]
    require(isinstance(first["types"], dict) and first["types"], "missing dictionary")
    classes = codebook(first, radius)
    policy = {k: first[k] for k in ("vocabulary_version", "types", "clock", "producer")}
    every = first.get("every", 1)
    runs = []
    budget = 0
    labels = 0
    for s in series:
        require(
            all(s[k] == v for k, v in policy.items())
            and s.get("every", 1) == every
            and ("descriptors" in s) == ("descriptors" in first)
            and s.get("descriptors") == first.get("descriptors"),
            "incompatible projections",
        )
        windows = census(s, classes)
        budget += len(windows) * len(classes)
        require(budget <= 1_000_000, "comparison table too large")
        require(
            not runs or windows[0]["time"] == runs[0]["windows"][0]["time"], "misaligned clocks"
        )
        end = next((i for i, w in enumerate(windows) if w["counts"] is None), len(windows))
        labels += sum(w["population"] for w in windows[1:end])
        require(labels <= 1_000_000, "comparison label budget exceeded")
        eligible = range(1, end - survival)
        empty = "incomplete_history" if end < len(windows) else "insufficient_window"
        control = null_windows(windows, seed, end)
        observed = ledger(windows, survival)
        shuffled = ledger(control, survival)
        runs.append(
            {
                "run": s["run"],
                "provenance": s.get("provenance"),
                "source_failure": s.get("failure"),
                "right_censored": s.get("censored"),
                "windows": windows,
                "observed": observed,
                "shuffled": shuffled,
                "shuffled_counts": [w["counts"] for w in control],
                "rate": rate(observed, eligible, empty),
                "shuffled_rate": rate(shuffled, eligible, empty),
            }
        )
    # Align the same clock slots with equal population at birth and every follow-up.
    matched = set()
    streak = 0
    for i, group in enumerate(zip(*(r["windows"] for r in runs))):
        sizes = {w["population"] for w in group}
        if None in sizes:
            break
        streak = streak + 1 if len(sizes) == 1 else 0
        if i > survival and streak > survival:
            matched.add(i - survival)
    for r in runs:
        r["matched_rate"] = rate(r["observed"], matched, "no_matched_exposure")
        r["matched_shuffled_rate"] = rate(r["shuffled"], matched, "no_matched_exposure")
    return {
        "schema": "biosphere.innovation.v1",
        "projection": policy,
        "every": every,
        "radius": radius,
        "metric": "manhattan" if "descriptors" in first else "categorical",
        "descriptors": first.get("descriptors"),
        "classes": classes,
        "survival": survival,
        "null": "innovation.v1",
        "seed": seed,
        "matched_times": [runs[0]["windows"][i]["time"] for i in sorted(matched)],
        "runs": runs,
    }
