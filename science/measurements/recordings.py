"""Reconstruct reports from the observation roster and raw sufficient statistics."""

import hashlib
import json
from pathlib import Path

from . import require, summarize
from .histograms import number


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate recording field")
    return dict(pairs)


def regular(path):
    require(path.is_file() and not path.is_symlink(), "expected a regular file: " + path.name)
    return path.read_bytes()


def census(meta, sample, group):
    require(len(group) == len(meta["types"]), "truncated census")
    status = group[0]["status"]
    valid = status == "valid"
    require(
        status in ("valid", "missing", "unsupported", "invalid_numeric", "incomplete"),
        "unknown census status",
    )
    total = 0
    for name, row in zip(sorted(meta["types"]), group, strict=True):
        require(
            row["run"] == meta["run"]
            and row["type_id"] == name
            and row["vocabulary_version"] == meta["vocabulary_version"]
            and type(row["time"]) is int
            and row["time"] == sample["time"]
            and row["status"] == status
            and row["valid"] is valid,
            "row identity mismatch",
        )
        count = row["count"]
        coverage = row["coverage"]
        require(
            coverage == group[0]["coverage"] and (coverage is None or number(coverage)),
            "inconsistent coverage",
        )
        if valid:
            require(
                coverage == 1 and type(count) is int and 0 <= count < 2**32,
                "invalid complete census",
            )
            total += count
        else:
            require(count is None and row["total"] is None, "unavailable census contains counts")
            if status == "incomplete":
                require(number(coverage) and 0 <= coverage < 1, "invalid partial coverage")
    if valid:
        require(
            total < 2**32
            and all(type(row["total"]) is int and row["total"] == total for row in group),
            "inconsistent census total",
        )


def load(folder, expected=None):
    folder = Path(folder)
    metadata = regular(folder / "series.json")
    identity = hashlib.sha256(metadata).hexdigest()
    require(expected is None or expected == identity, "series digest mismatch")
    source = json.loads(metadata, object_pairs_hook=unique)
    raw = regular(folder / "histograms.jsonl")
    require(
        hashlib.sha256(raw).hexdigest() == source["histograms_sha256"], "histogram digest mismatch"
    )
    require(
        source["mode"] == "observe" and type(source["version"]) is int and source["version"] == 1,
        "unsupported report",
    )
    require(isinstance(source["series"], list) and source["series"], "empty roster")
    rows = [json.loads(line, object_pairs_hook=unique) for line in raw.splitlines()]
    offset, runs, seen = 0, [], set()
    for meta in source["series"]:
        require(
            all(
                isinstance(meta[k], str) and meta[k]
                for k in ("run", "producer", "vocabulary_version", "clock")
            )
            and meta["run"] not in seen,
            "invalid or duplicate run",
        )
        seen.add(meta["run"])
        names = meta["types"]
        require(
            isinstance(names, dict)
            and names
            and all(k and isinstance(v, str) and v for k, v in names.items()),
            "invalid vocabulary",
        )
        every = meta["every"]
        samples = meta["samples"]
        require(
            type(every) is int
            and every > 0
            and isinstance(samples, list)
            and samples
            and len(samples) * len(names) <= 1000000,
            "invalid observation schedule",
        )
        start = offset
        previous = None
        for sample in samples:
            t = sample["time"]
            require(
                type(t) is int and t >= 0 and (previous is None or t == previous + every),
                "invalid observation cadence",
            )
            previous = t
            census(meta, sample, rows[offset : offset + len(names)])
            offset += len(names)
        runs.append(summarize(meta, rows[start:offset], source["survival_intervals"]))
    require(offset == len(rows), "unexpected rows")
    return metadata, raw, {"version": 1, "mode": "observe", "runs": runs, "series_sha256": identity}


def recompute(folder, *, expected_series_sha256=None):
    """Return a new report without opening or trusting a prior report."""
    return load(folder, expected_series_sha256)[2]
