"""Finite project designs. Materialize every proposal before journal admission."""

import itertools
import math

from .event_rng import Stream
from .plan import digest, integer, require


def categories(values):
    require(isinstance(values, list) and 0 < len(values) <= 1024, "expected 1 to 1024 axis values")
    require(all(type(v) in (int, float, str, bool) for v in values), "expected scalar axis values")
    require(len(set(values)) == len(values), "duplicate axis values")
    return values


def sampler(pointer, spec, seed, strata=None):
    require(isinstance(spec, dict), "expected random axis definition")
    kind = spec.get("kind")
    # Site addresses depend on the parameter, never the traversal or worker order.
    site = digest(["project.axis.v1", pointer])
    if kind == "categorical":
        require(strata is None, "Latin axes must be continuous")
        require(set(spec) == {"kind", "values"}, "invalid categorical axis")
        options = categories(spec["values"])
        stream = Stream(seed, "categorical", "search")
        return lambda i: options[stream.bounded(i, site, 0, len(options))]
    require(
        kind in ("linear", "log") and set(spec) == {"kind", "min", "max"}, "invalid random axis"
    )
    lo, hi = spec["min"], spec["max"]
    require(
        all(type(x) in (int, float) and -1e300 <= x <= 1e300 for x in (lo, hi)) and lo < hi,
        "expected increasing finite axis bounds",
    )
    stream = Stream(seed, kind, "search")
    if strata is not None:
        order = list(range(strata))
        permutation = Stream(seed, "latin-order", "search")
        for j in range(strata - 1, 0, -1):
            pick = permutation.bounded(j, site, 0, j + 1)
            order[j], order[pick] = order[pick], order[j]
        jitter = Stream(seed, "latin-jitter", "search")

    def draw(i):
        if strata is None:
            return stream.uniform(i, site)
        return (order[i] + jitter.uniform(i, site)) / strata

    if kind == "log":
        require(lo > 0, "log axis requires positive bounds")
        lower, upper = math.log(lo), math.log(hi)
    else:
        lower, upper = lo, hi

    def sample(i):
        x = lower + (upper - lower) * draw(i)
        value = math.exp(x) if kind == "log" else x
        if strata is not None:
            decoded = math.log(value) if kind == "log" else value
            require(
                lo <= value <= hi
                and upper > lower
                and math.floor((decoded - lower) / (upper - lower) * strata) == order[i],
                "axis cannot represent Latin stratum",
            )
        return value

    return sample


def expand(design):
    require(isinstance(design, dict), "expected design object")
    method = design.get("method")
    require(method in ("grid", "random", "latin"), "expected grid, random or latin design")
    required = {"method", "axes", "recipe"}
    if method != "grid":
        required.update(("count", "seed"))
    require(set(design) - {"engine"} == required, "expected a bounded design with explicit axes")
    require(isinstance(design["recipe"], str), "expected design recipe path")
    axes = design["axes"]
    require(isinstance(axes, dict) and 1 <= len(axes) <= 128, "expected 1 to 128 axes")
    keys = sorted(axes)
    if method == "grid":
        dimensions = [categories(axes[k]) for k in keys]
        require(math.prod(map(len, dimensions)) <= 1024, "grid exceeds 1024 proposals")
        vectors = (dict(zip(keys, point, strict=True)) for point in itertools.product(*dimensions))
    else:
        seed = integer(design["seed"], 0)
        count = integer(design["count"], 1, 1024)
        draws = {k: sampler(k, axes[k], seed, count if method == "latin" else None) for k in keys}
        vectors = ({k: draw(i) for k, draw in draws.items()} for i in range(count))
    base = {k: design[k] for k in ("recipe", "engine") if k in design}
    return [
        dict(base, id=f"point-{i:04d}", kind="study", overrides=values)
        for i, values in enumerate(vectors)
    ]
