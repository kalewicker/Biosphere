"""Biosphere measurement API v1. Accepts data only and never invokes a worker."""
from .histograms import measure, normalize, require
from .regimes import classify


def evaluate(series, survival=2):
    metadata, rows = normalize(series)
    return metadata, rows, summarize(metadata, rows, survival)


def summarize(series, rows, survival):
    metrics, size = measure(rows, series["samples"], survival)
    report = dict(run=series["run"], vocabulary_version=series["vocabulary_version"],
                  type_order=sorted(series["types"]), producer=series["producer"],
                  clock=series["clock"], every=series["every"], survival_intervals=survival,
                  equal_sample_size=size, log_base="e", measurements=metrics,
                  regime=classify(series, metrics))
    for key in ("provenance", "failure"):
        if key in series:
            report[key] = series[key]
    return report


def analyze(series, survival=2):
    require(isinstance(series, list) and series, "expected a nonempty series list")
    require(len({s["run"] for s in series}) == len(series), "duplicate run")
    results = [evaluate(s, survival) for s in series]
    return (dict(version=1, mode="observe", survival_intervals=survival,
                 series=[m for m, _, _ in results]),
            [row for _, rows, _ in results for row in rows],
            dict(version=1, mode="observe", runs=[r for _, _, r in results]))
