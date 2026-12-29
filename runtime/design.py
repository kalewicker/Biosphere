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


def sampler(pointer, spec, seed):
    require(isinstance(spec, dict), "expected random axis definition")
    kind = spec.get("kind")
    # Site addresses depend on the parameter, never the traversal or worker order.
    site = digest(["project.axis.v1", pointer])
    if kind == "categorical":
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
    if kind == "log":
        require(lo > 0, "log axis requires positive bounds")
        return lambda i: math.exp(
            math.log(lo) + (math.log(hi) - math.log(lo)) * stream.uniform(i, site)
        )
    return lambda i: lo + (hi - lo) * stream.uniform(i, site)


def expand(design):
    require(isinstance(design, dict), "expected design object")
    method = design.get("method")
    require(method in ("grid", "random"), "expected grid or random design")
    required = {"method", "axes", "recipe"}
    if method == "random":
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
        draws = {k: sampler(k, axes[k], seed) for k in keys}
        vectors = ({k: draw(i) for k, draw in draws.items()} for i in range(count))
    base = {k: design[k] for k in ("recipe", "engine") if k in design}
    return [
        dict(base, id=f"point-{i:04d}", kind="study", overrides=values)
        for i, values in enumerate(vectors)
    ]
