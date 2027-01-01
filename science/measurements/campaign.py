"""Read-only adapters for trusted local v1 Biosphere recordings."""
from collections import Counter
from hashlib import sha256
import json
import math
import struct

from .histograms import require

PROFILES = {
    "life": ("life", "tick", "life.live_moore.v1", {str(i): f"{i} live neighbors" for i in range(9)}),
    "field": ("field", "step", "gray_scott.v_bins.v1",
              {"low": "V < 0.01", "middle": "0.01 <= V < 0.1", "high": "V >= 0.1"}),
    "hypergraph": ("hg", "batch", "ordered.distinct_nodes.v1",
                   {str(i): f"{i} distinct nodes in triple" for i in range(1, 4)}),
}


def verified(path, expected, limit):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
            f"missing or oversized recording {path.name}")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, f"digest mismatch for {path.name}")
    return raw


def frame(kind, raw, t, params):
    if kind == "hypergraph":
        magic, grow, batch, _, _, size = struct.unpack_from("<8s5I", raw)
        require(magic == b"BSHGRF01" and batch == t and len(raw) == 28+16*size
                and grow == (params["rule"] == "double_live"), "invalid ordered checkpoint")
        counts = Counter(str(len({a, b, c})) for _, a, b, c in struct.iter_unpack("<4I", raw[28:]))
        # Include allocator state and ordered edge IDs, exclude clock and cumulative work.
        state = raw[16:20]+raw[28:]
        return dict(time=t, counts=counts, state=sha256(state).hexdigest())
    w, h = params["width"], params["height"]
    if kind == "field":
        require(struct.unpack_from("<8s3I", raw) == (b"BSGRAY01", w, h, t)
                and len(raw) == 36+8*w*h, "invalid field frame")
        counts = Counter()
        for u, v in struct.iter_unpack("<ff", raw[36:]):
            require(math.isfinite(u) and math.isfinite(v), "nonfinite field")
            counts["low" if v < .01 else "middle" if v < .1 else "high"] += 1
        return dict(time=t, counts=counts, state=sha256(raw[36:]).hexdigest())
    periodic = params["boundary"] == "periodic"
    cells = raw[28:]
    require(struct.unpack_from("<8sIIIQ", raw) == (b"BSLIFE01", w, h, periodic, t)
            and len(cells) == w*h and max(cells) <= 1, "invalid Life frame")
    counts = Counter()
    for j, alive in enumerate(cells):
        if alive:
            y, x = divmod(j, w)
            neighbors = sum(cells[(b % h)*w + a % w] for a in range(x-1, x+2)
                            for b in range(y-1, y+2) if (x, y) != (a, b)
                            and (periodic or (0 <= a < w and 0 <= b < h)))
            counts[str(neighbors)] += 1
    return dict(time=t, counts=counts, viable=sum(counts.values()), state=sha256(cells).hexdigest())


def translated(left, right, w, h):
    """Detect a translated copy, including a glider crossing a periodic boundary."""
    if not left or left == right or len(left) != len(right):
        return False
    x, y = next(iter(left))
    for a, b in right:
        if all(((u+a-x) % w, (v+b-y) % h) in right for u, v in left):
            return True
    return False


def observe(root):
    lock = json.loads((root / "study.lock.json").read_bytes())
    kind = lock["profile"]
    require(kind in PROFILES, "requires a native Life, field or hypergraph campaign")
    ext, clock, version, types = PROFILES[kind]
    data = []
    for job in lock["jobs"]:
        run = job["run_id"]
        directory = root / "runs" / run / "attempts/1"
        params = lock["models"][job["model_sha256"]]["parameters"]
        attempt = sha256((lock["campaign_id"]+run+"1").encode()).hexdigest()
        item = dict(run=run, producer=version, clock=clock, vocabulary_version=version,
                    types=types, structural_types=True, autonomous=True, state_scope="full",
                    provenance=dict(campaign=lock["campaign_id"], attempt=attempt, treatment=job["treatment"],
                                    seed=job["seed"], parent=lock.get("restore", {}).get("parent")))
        data.append(item)
        if not (directory / "outcome.json").exists():
            item.update(samples=[dict(time=lock.get("restore", {}).get("tick", 0))], failure="no outcome")
            continue
        outcome = json.loads((directory / "outcome.json").read_bytes())
        require(outcome["attempt_id"] == attempt and outcome["run_id"] == run, "attempt identity mismatch")
        item["provenance"].update(state=outcome["state"], reason=outcome["reason"],
                                  elapsed_ms=outcome["elapsed_ms"])
        output = directory / "output"
        if outcome["state"] not in ("completed", "stopped") or not (output / "evidence.json").exists():
            item.update(samples=[dict(time=lock.get("restore", {}).get("tick", 0))],
                        failure="no accepted evidence")
            continue
        limit = 256 * 1024 if kind == "field" else 65536
        evidence = verified(output / "evidence.json", outcome["evidence_sha256"], limit)
        trace = json.loads(evidence)
        item["provenance"].update(evidence_sha256=outcome["evidence_sha256"], backend=trace["backend"])
        record = lock["recipe"]["record"]
        if kind == "life":
            cadence = next(o["every"] for o in record["observations"] if o["reducer"] == "snapshot")
            item["viability"] = "live_cells"
        elif kind == "field":
            cadence = record["snapshot_every"]
        else:
            cadence = 1
            item.update(budget=params["edge_cap"], growth_model=params["rule"], censored=outcome["state"] == "stopped")
            item["provenance"].update(attempted=trace["attempted_batches"], committed=trace["committed_batches"])
        item["every"] = cadence
        stop = trace["end"] if kind == "hypergraph" else lock["recipe"]["execution"]["stop"]["at"]
        start = trace["start"]
        times = range(start + (-start % cadence), stop+1, cadence)
        item["samples"] = []
        recent = {}
        for t in times:
            path = output / f"{t}.{ext}"
            if str(t) not in trace["sha256"] or not path.exists():
                item["samples"].append(dict(time=t, failure=f"unavailable {path.name}"))
                continue
            raw = verified(path, trace["sha256"][str(t)], 16*1024*1024+36)
            sample = frame(kind, raw, t, params)
            if kind == "life":
                require(sample["viable"] == trace["counts"][t-start], "Life count mismatch")
                if params["boundary"] == "periodic" and sample["viable"] <= 128:
                    w, h = params["width"], params["height"]
                    sites = {(i % w, i // w) for i, value in enumerate(raw[28:]) if value}
                    recent[t] = sites
                    sample["moving"] = any(translated(recent.get(t-lag), sites, w, h)
                                           for lag in range(1, 5))
                    recent.pop(t-4, None)
            if kind == "hypergraph":
                require(sum(sample["counts"].values()) == trace["live_counts"][t-start], "edge count mismatch")
            item["samples"].append(sample)
        if not item["samples"]:
            item["samples"].append(dict(time=start, failure="no scheduled observations"))
    return data
