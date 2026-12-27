"""SYS08. Compare raw CPU draws, including legacy streams and rejection retries."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
from pathlib import Path
from threading import Barrier, get_ident
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from discovery import model as discovery
from engines.neural import model as neural
from runtime import event_rng as rng
from runtime import lineage


def hash_record(fields):
    return sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def independent(seed, process, purpose, tick, site, slot, index, retry):
    key = hash_record(["address.v1", process, tick, site, slot])
    raw = hash_record(["rng.v2", seed, "stream." + purpose, key, index, retry])
    return int(raw[:16], 16)


def invalid(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError(args)


if not __debug__:
    raise RuntimeError("run with assertions enabled")

stream = rng.Stream(17, "h2", "observer")
assert stream.word(4, "c93179f4af648cb54b05be65bf8c1c70") == 0x5C6F6580D7C26D7A
assert stream.word(5, 10, slot=2) == 0xD2C2517DBBF0454B
assert stream.bounded(5, 10, 0, 2**63 + 1, slot=2) == 0x7A3F7E560392470D
assert stream.uniform(5, 10, slot=2) == (0xD2C2517DBBF0454B >> 11) / 2**53
assert stream.bounded(5, 10, 0, 2**64, slot=2) == 0xD2C2517DBBF0454B
invalid(rng.Stream, True, "a", "observer")
invalid(rng.Stream, 17, "a", "unregistered")
invalid(rng.Stream, 17, "a/b", "observer")
invalid(stream.word, 2**64, 0)
invalid(stream.word, 0, False)
invalid(stream.word, 0, 1, 2**64)
invalid(stream.word, 0, 1, slot=2**32)
invalid(stream.word, 0, 1, retry=2**32)
invalid(stream.bounded, 0, 1, 0, 2**64 + 1)

addresses = list(
    product(
        (17, 18),
        ("a", "b"),
        ("initialization", "mutation", "simulation", "observer", "search"),
        (0, 2**64 - 1),
        (1, "1"),
        (0, 2**32 - 1),
        (0, 2**64 - 1),
        (0, 2**32 - 1),
    )
)
expected = {key: independent(*key) for key in addresses}
assert len(set(expected.values())) == len(addresses)


def draw(key):
    seed, process, purpose, tick, site, slot, index, retry = key
    raw = rng.Stream(seed, process, purpose).word(tick, site, index, slot=slot, retry=retry)
    return key, raw


with ThreadPoolExecutor(4) as workers:
    assert dict(workers.map(draw, reversed(addresses))) == expected

# Force all four workers to participate in one H2 batch, even on a single core.
parents = [f"{i:032x}" for i in range(4)]
baseline = lineage.step(parents, 17, 3)
barrier = Barrier(4)
original = lineage.priorities
workers_seen = {}


def concurrent(seed, parent):
    workers_seen[parent] = get_ident()
    barrier.wait(timeout=10)
    return original(seed, parent)


with patch.object(lineage, "priorities", concurrent), ThreadPoolExecutor(4) as workers:
    assert lineage.step(parents, 17, 3, pool=workers) == baseline
assert len(set(workers_seen.values())) == 4


# Keep frozen E07 and E09 encodings. Run independent stream producers in
# different orders with observer traffic between draws, outside study execution.
def legacy(spec, sample):
    profile, domain, count = spec
    words = []
    if profile == "E07":
        pool_size = {"rules": 130560, "promotion": 56}.get(domain, 256)
        for row in discovery.draw(domain, range(pool_size), count):
            if sample:
                stream.word(row["counter"], "discovery")
            for raw in row["words"]:
                key = f"E07-v1/70017/{domain}/{len(words)}"
                assert raw == sha256(key.encode()).hexdigest()[:16]
                words.append(raw)
    else:
        for i in range(count):
            if sample:
                stream.word(i, "neural")
            raw = neural.word(domain, i)
            assert raw == sha256(f"E09-v1/{domain}/{i}".encode()).digest()
            words.append(raw)
    return spec, words


specs = [("E07", "rules", 64), ("E07", "promotion", 8)]
specs += [
    ("E07", f"initial/{s}", 64)
    for s in discovery.CFG["discovery_seeds"] + discovery.CFG["validation_seeds"]
]
specs += [
    ("E09", f"{kind}/{s}", n)
    for s in neural.CFG["founders"]
    for kind, n in (("weight", 12), ("sensors", 12), ("prune", 8))
]
specs += [("E09", f"noise/{i}", 128) for i in range(32)]
specs += [("E09", f"order/{i}", 32) for i in range(sum(neural.CFG["blocks"].values()))]
serial = dict(legacy(spec, False) for spec in specs)
with ThreadPoolExecutor(4) as workers:
    assert dict(workers.map(lambda spec: legacy(spec, True), reversed(specs))) == serial
