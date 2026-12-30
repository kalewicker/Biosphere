"""Frozen E07-v1 sampling, local pattern census and selection."""

import json
from collections import Counter
from hashlib import sha256
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = (ROOT / "protocols/discovery-e07.md").read_bytes()
SETTINGS = (ROOT / "examples/discovery-e07.json").read_bytes()
if (
    sha256(DESIGN).hexdigest() != "140a11d6bb1292157c0606bef81d95f2a258296980b46607c00c538cda4e673c"
    or sha256(SETTINGS).hexdigest()
    != "54f5c2d26e84cc9dee0a5ce83c1765de7f00011f62f3ca45e9134b708ecfc1ff"
):
    raise ValueError("E07-v1 design changed")
CFG = json.loads(SETTINGS)
SIDE = CFG["side"]
FORK = CFG["fork_tick"]
STOP = CFG["long_stop"]
QUOTA = CFG["per_policy"]


def masks(rule):
    return 2 * (1 + rule // 512), rule % 512


def draw(domain, candidates, count, master_seed=CFG["master_seed"]):
    pool = list(candidates)
    counter = 0
    for _ in range(count):
        n = len(pool)
        words = []
        while True:
            key = f"E07-v1/{master_seed}/{domain}/{counter}"
            raw = sha256(key.encode()).digest()[:8]
            words.append(raw.hex())
            counter += 1
            word = int.from_bytes(raw, "big")
            if word < 2**64 - 2**64 % n:
                break
        yield {
            "counter": counter - len(words),
            "words": words,
            "pool": n,
            "index": word % n,
            "item": pool.pop(word % n),
        }


def propose():
    starts = {}
    for seed in CFG["discovery_seeds"] + CFG["validation_seeds"]:
        cells = bytearray(SIDE**2)
        for pick in draw(f"initial/{seed}", range(len(cells)), CFG["initial_live"]):
            cells[pick["item"]] = 1
        starts[str(seed)] = cells.hex()
    return {
        "settings": CFG,
        "design_sha256": sha256(DESIGN).hexdigest(),
        "starts": starts,
        "proposals": list(draw("rules", range(130560), CFG["rules"])),
        "budget": {
            "discovery": 192,
            "parents": 80,
            "descendants": 160,
            "trials": 432,
            "updates": 6016,
            "cell_updates": 1540096,
        },
    }


def selections(scores, quota=QUOTA, master_seed=CFG["master_seed"]):
    # Dict insertion order is proposal order, including ties and the residual pool.
    ranked = sorted(scores, key=scores.get, reverse=True)
    for rank, rule in enumerate(ranked[:quota], 1):
        yield {"rule": rule, "policy": "diversity", "rank": rank, "score": scores[rule]}
    remaining = [r for r in scores if r not in ranked[:quota]]
    for pick in draw("promotion", remaining, quota, master_seed):
        yield {"rule": pick["item"], "policy": "random", "draw": pick}


OFFSETS = [(x, y) for y in (-1, 0, 1) for x in (-1, 0, 1) if x or y]
NEIGHBORS = [
    [((i // SIDE + y) % SIDE) * SIDE + (i % SIDE + x) % SIDE for x, y in OFFSETS]
    for i in range(SIDE**2)
]


def canonical(mask):
    images = []
    for sign in (1, -1):
        points = [(sign * x, y) for j, (x, y) in enumerate(OFFSETS) if mask & (1 << j)]
        for _ in range(4):
            images.append(sum(1 << OFFSETS.index(p) for p in points))
            points = [(-y, x) for x, y in points]
    return min(images)


TYPE = [canonical(m) for m in range(256)]


def richness(counts):
    n = sum(counts.values())
    size = CFG["sample_size"]
    if n < size:
        return 0
    total = comb(n, size)
    return sum(total - comb(n - k, size) for k in counts.values()) * 1000000 // total


def endpoints(history, prior):
    seen = set(prior)
    retained, pending = [], []
    for t, counts in enumerate(history):
        if t > FORK:
            for key in sorted(counts.keys() - seen):
                end = t + CFG["retention"]
                if end > STOP:
                    pending.append(key)
                elif all(key in h for h in history[t + 1 : end + 1]):
                    retained.append(key)
        seen.update(counts)
    return {"survived": bool(history[-1]), "retained": retained, "pending": pending}


def observe(rule, frames, prefix=None):
    """Check native transitions independently before accepting any measurement."""
    history = []
    for t, grid in enumerate(frames):
        counts = Counter()
        following = frames[t + 1] if t + 1 < len(frames) else None
        birth, survival = masks(rule)
        for i, sites in enumerate(NEIGHBORS):
            neighbors = [grid[j] for j in sites]
            if following is not None:
                table = survival if grid[i] else birth
                if following[i] != ((table >> sum(neighbors)) & 1):
                    raise ValueError(f"transition mismatch at update {t + 1}, site {i}")
            if grid[i]:
                counts[TYPE[sum(v << j for j, v in enumerate(neighbors))]] += 1
        history.append(counts)
    if prefix is None and len(frames) == CFG["short_stop"] + 1:
        return {"scores": [richness(history[t]) for t in CFG["score_ticks"]]}, history
    if prefix is None:
        return endpoints(history, ()), history
    return endpoints(prefix[:FORK] + history, prefix[FORK]), history
