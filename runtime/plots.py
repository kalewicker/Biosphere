"""Display reduction and exact, coverage-aware native observation contrasts."""

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .plan import require


def envelope(points, start, end, pixels, stride=1):
    """Return runs of first, minimum, maximum and last in source order.

    Points are increasing (time, value) pairs. Never bridge an invalid window,
    even if both sides of the gap fall in a single device pixel.
    """
    require(end >= start and pixels > 0 and stride > 0, "Invalid plot domain")
    runs = []
    run = []
    bucket = None
    last = None

    def flush():
        if bucket is not None:
            run.extend(sorted({first, low, high, final}))

    for t, value in points:
        if not start <= t <= end:
            continue
        if last is not None:
            require(t > last, "Non-increasing plot coordinates")
        valid = value is not None and math.isfinite(value)
        if not valid or (last is not None and t - last != stride):
            flush()
            if run:
                runs.append(run)
            run = []
            bucket = None
        last = t
        if not valid:
            continue
        column = min(pixels - 1, (t - start) * pixels // max(1, end - start))
        if column != bucket:
            flush()
            bucket = column
            first = low = high = (t, value)
        if value < low[1]:
            low = (t, value)
        if value > high[1]:
            high = (t, value)
        final = (t, value)
    flush()
    if run:
        runs.append(run)
    return runs


def valid(track, t):
    s = track.samples.get(t)
    if not s:
        return False
    return (
        s["status"] == "valid"
        and s["value"] is not None
        and math.isfinite(s["value"])
        and s["fraction"] == 1
        and s["observed"] == s["expected"] > 0
        and s["actual_time"] == t
        and s["window"] == [t, t + track.definition["width"]]
    )


def values(track):
    return {t: s["value"] if valid(track, t) else None for t, s in sorted(track.samples.items())}


def midranks(data):
    """Percentile of each valid sample within its own series, averaging ties."""
    ordered = sorted(v for v in data.values() if v is not None)
    return {
        t: 50 * (bisect_left(ordered, v) + bisect_right(ordered, v)) / len(ordered)
        for t, v in data.items()
        if v is not None
    }


def incompatibility(a, b):
    for key in ("clock", "phase", "units", "observer", "subject", "stride", "width"):
        if a.definition[key] != b.definition[key]:
            return f"Different {key}"
    if a.definition != b.definition:
        return "Different measure definitions"
    for key in ("profile", "task", "attempt", "seed"):
        if a.row[key] != b.row[key]:
            return f"Different {key}"
    if a.row["worker"] == b.row["worker"]:
        return "Select two workers"
    if (min(a.samples) - min(b.samples)) % a.definition["stride"]:
        return "Offset sample windows"
    return ""


@dataclass
class Contrast:
    """Display-only derived values, without an individual worker identity."""

    definition: dict
    samples: dict
    name: str


def difference(a, b):
    """B minus A under the identity map on a single attempt's logical clock."""
    issue = incompatibility(a, b)
    require(not issue, issue)
    samples = {}
    for t in sorted(a.samples.keys() | b.samples.keys()):
        covered = int(valid(a, t)) + int(valid(b, t))
        ok = covered == 2
        delta = b.samples[t]["value"] - a.samples[t]["value"] if ok else None
        require(delta is None or math.isfinite(delta), "Nonfinite contrast")
        samples[t] = {
            "window": [t, t + a.definition["width"]],
            "value": delta,
            "actual_time": t if ok else None,
            "status": "valid" if ok else "missing",
            "reason": None if ok else "Incomplete pair",
            "expected": 2,
            "observed": covered,
            "fraction": covered / 2,
        }
    return Contrast(
        name=f"{b.name} − {a.name}",
        definition={**b.definition, "observer": "B − A · " + a.definition["observer"]},
        samples=samples,
    )
