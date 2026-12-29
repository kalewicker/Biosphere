"""Exact finite-window information and an encoding-dependent compression proxy."""

import hashlib
import json
import math
import struct
import zlib
from bisect import bisect_left
from collections import Counter
from pathlib import Path

from .histograms import require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def shuffle(items, seed, domain):
    # Index keys keep equal values distinct and avoid dependence on a global RNG.
    order = sorted(range(len(items)), key=lambda i: digest(f"{domain}/{seed}/{i}".encode()))
    return [items[i] for i in order]


def entropy(counts):
    n = sum(counts.values())
    if not n:
        return None
    return math.fsum((c / n) * math.log(n / c) for c in counts.values())


def information(left, right, absent):
    joint = Counter(zip(left, right, strict=True))
    hx, hy, hxy = entropy(Counter(left)), entropy(Counter(right)), entropy(joint)
    return {
        "status": "valid" if joint else absent,
        "past_entropy": hx,
        "future_entropy": hy,
        "joint_entropy": hxy,
        "information": hx + hy - hxy if joint else None,
        "joint_counts": [[list(a), list(b), n] for (a, b), n in sorted(joint.items())],
    }


def compression(symbols, seed):
    if not symbols or None in symbols:
        return {"status": "missing" if symbols else "insufficient_window", "value": None}

    def encode(items):
        return b"".join(struct.pack("<I", x) for x in items)

    def measure(data):
        packed = zlib.compress(data, level=9)
        sites = len(data) // 4
        return {
            "sites": sites,
            "input_sha256": digest(data),
            "bytes": len(packed),
            "bytes_per_site": len(packed) / sites,
        }

    data = encode(symbols)
    return {
        "status": "valid",
        "encoder": "zlib",
        "version": zlib.ZLIB_RUNTIME_VERSION,
        "level": 9,
        "window_bits": 15,
        "strategy": "default",
        "header_bytes": 2,
        "trailer_bytes": 4,
        "layout": "u32le",
        "order": "chronological",
        "block_sites": len(symbols),
        "framing": "one stream per variant",
        "observed": measure(data),
        "shuffled": measure(encode(shuffle(symbols, seed, "sites"))),
        "repeated": measure(data * 2),
    }


def project(values, training, bins):
    if training is None:
        require(
            bins is None and all(v is None or type(v) is int and 0 <= v < 2**32 for v in values),
            "expected unsigned 32-bit symbols or a training prefix and bin count",
        )
        return values, {"method": "identity", "training": 0}
    require(
        type(training) is int
        and type(bins) is int
        and 2 <= bins <= 256
        and bins <= training < len(values),
        "invalid training prefix or bins",
    )
    require(
        all(
            v is None
            or type(v) is int
            and -(2**53) <= v <= 2**53
            or type(v) is float
            and math.isfinite(v)
            for v in values
        ),
        "invalid numeric observation",
    )
    require(None not in values[:training], "incomplete training prefix")
    fit = sorted(values[:training])
    edges = sorted({fit[(i * training - 1) // bins] for i in range(1, bins)})
    return [None if v is None else bisect_left(edges, v) for v in values[training:]], {
        "method": "nearest_rank_upper_inclusive",
        "training": training,
        "requested_bins": bins,
        "edges": edges,
    }


def analyze(values, *, past, future, gap, circular=False, seed=0, training=None, bins=None):
    """One sample per clock slot. None retains a missing slot. Training never enters scoring."""
    require(isinstance(values, list) and len(values) <= 65536, "expected at most 65536 samples")
    require(
        type(circular) is bool and type(seed) is int and 0 <= seed < 2**64, "invalid control policy"
    )
    require(
        all(type(x) is int and 1 <= x <= 64 for x in (past, future))
        and type(gap) is int
        and 0 <= gap <= 65536,
        "invalid predictive window",
    )
    symbols, quantizer = project(values, training, bins)
    n = len(symbols)
    span = past + gap + future
    expected = n if circular and n >= span else max(0, n - span + 1)
    require(expected * (past + future) <= 1_048_576, "window budget exceeded")
    tape = symbols + symbols if circular else symbols
    missing = [0]
    for symbol in tape:
        missing.append(missing[-1] + int(symbol is None))
    starts = [i for i in range(expected) if missing[i + span] == missing[i]]
    left = [tuple(tape[i : i + past]) for i in starts]
    right = [tuple(tape[i + past + gap : i + span]) for i in starts]
    absent = "missing" if expected else "insufficient_window"
    # Rotate future words within each contiguous run of usable starts only.
    shifted, runs = [], []
    a = 0
    while a < len(starts):
        b = a + 1
        while b < len(starts) and starts[b] == starts[b - 1] + 1:
            b += 1
        k = (b - a) // 2
        shifted.extend(right[a + k : b] + right[a : a + k])
        runs.append([starts[a], starts[b - 1] + 1, k])
        a = b
    counts = Counter(x for x in symbols if x is not None)
    return {
        "schema": "biosphere.information.v1",
        "code_sha256": digest(Path(__file__).read_bytes()),
        "input_sha256": digest(json.dumps(values, allow_nan=False, separators=(",", ":")).encode()),
        "quantizer": quantizer,
        "samples": n,
        "observed": sum(counts.values()),
        "missing_ordinals": [i for i, x in enumerate(symbols) if x is None],
        "symbol_counts": sorted([x, c] for x, c in counts.items()),
        "entropy": {
            "status": "valid" if counts else "missing" if n else "insufficient_window",
            "value": entropy(counts),
        },
        "estimator": "empirical_plugin",
        "units": "nats",
        "uncertainty": None,
        "past": past,
        "future": future,
        "gap": gap,
        "circular": circular,
        "expected_pairs": expected,
        "matched_pairs": len(starts),
        "observed_pairs": information(left, right, absent),
        "seed": seed,
        "shuffle": "sha256_index_v1",
        "shuffled_future": information(left, shuffle(right, seed, "future"), absent),
        "shift_runs": runs,
        "shifted_future": information(left, shifted, absent),
        "compression": compression(symbols, seed),
    }
