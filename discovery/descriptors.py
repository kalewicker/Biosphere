"""Calibration, novelty and fixed-bin competition on frozen candidate sets."""

import math
from bisect import bisect_right

from runtime.plan import integer, name, require


def numeric(value):
    return type(value) in (int, float) and -1e100 <= value <= 1e100


def fit(spec):
    require(
        isinstance(spec, dict) and spec.keys() == {"version", "training"},
        "expected descriptor version and training set",
    )
    name(spec["version"])
    training = spec["training"]
    require(isinstance(training, dict) and 2 <= len(training) <= 1024, "invalid training set")
    first = next(iter(training.values()))
    require(isinstance(first, dict) and 1 <= len(first) <= 16, "invalid descriptor dimensions")
    for key, row in training.items():
        name(key)
        require(
            isinstance(row, dict)
            and row.keys() == first.keys()
            and all(map(numeric, row.values())),
            "incomplete calibration",
        )
    bounds = {}
    for axis in sorted(first):
        values = [row[name(axis)] for row in training.values()]
        if min(values) < max(values):
            bounds[axis] = [min(values), max(values)]
    require(bounds, "no active descriptor dimensions")
    return {
        "version": spec["version"],
        "training_ids": sorted(training),
        "bounds": bounds,
        "inactive": sorted(first.keys() - bounds.keys()),
    }


def normalize(outcomes, scale):
    point = []
    for axis, (lo, hi) in scale["bounds"].items():
        v = outcomes.get(axis)
        if not numeric(v):
            return None
        x = (v - lo) / (hi - lo)
        require(math.isfinite(x), "descriptor scale overflow")
        point.append(x)
    return point


def nearest(candidate, pool, k):
    """The mapping includes the point itself. IDs break equal-distance ties."""
    integer(k, 1, 1024)
    if len(pool) <= k:
        return None
    ordered = sorted(
        (math.dist(pool[candidate], point), key) for key, point in pool.items() if key != candidate
    )[:k]
    return {"score": math.fsum(d for d, _ in ordered) / k, "neighbors": [key for _, key in ordered]}


def bin_edges(spec, scale):
    require(
        isinstance(spec, dict) and spec.keys() == scale["bounds"].keys(),
        "expected bins on active dimensions",
    )
    result = []
    for axis in scale["bounds"]:
        edges = spec[axis]
        require(
            isinstance(edges, list)
            and 2 <= len(edges) <= 1025
            and all(map(numeric, edges))
            and sorted(set(edges)) == edges,
            "invalid bin edges",
        )
        result.append(edges)
    return result


def cell(point, edges):
    indices = []
    for x, limits in zip(point, edges, strict=True):
        if not limits[0] <= x <= limits[-1]:
            return None
        indices.append(min(bisect_right(limits, x) - 1, len(limits) - 2))
    return tuple(indices)


def compete(previous, entries, cohort):
    """Resolve a barrier in ascending candidate ID and retain each replacement."""
    champions = dict(previous)
    history = []
    for key, (position, score) in sorted(entries.items()):
        old = champions.get(position)
        if old is None or (-score, key) < (-old["score"], old["id"]):
            winner = {"id": key, "score": score}
            champions[position] = winner
            history.append(
                {"cohort": cohort, "cell": list(position), "winner": winner, "displaced": old}
            )
    return champions, history
