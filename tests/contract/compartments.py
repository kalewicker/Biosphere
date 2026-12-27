"""S03 boundary, observation, inference and receipt contracts."""

import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.compartment_analysis import decision, summarize
from benchmarks.compartments import diagnostics, trajectory, verify
from engines.chemistry import transport, world
from engines.chemistry.compartments import (
    CONTROLS,
    SIZE,
    matching,
    react,
    shuffle,
    tile,
)


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid observation accepted")


# Every direction and phase, including reversed edges at periodic seams.
state = world.apply(list(world.initial({"seed": 77, "stock": 144, "side": 16})), SIZE)
atoms = world.inventory(state)
directions = set()
for t in range(1, 65):
    edges = list(matching(77, t, True))
    assert edges == list(world.edges(16, 77, t))
    closed = list(matching(77, t, False))
    assert sorted(i for pair in closed for i in pair) == list(range(SIZE))
    for (i, j), (a, b) in zip(edges, closed, strict=True):
        assert i == a and tile(a) == tile(b)
        assert j == b or tile(i) != tile(j)
        directions.add((i % 4 - b % 4, (i // 16) % 4 - (b // 16) % 4))
    moved = world.apply(list(shuffle(state, 77, t)), SIZE)
    assert all(state[i]["heat"] == moved[i]["heat"] for i in state)
    positions = {c["entity"]: tile(i) for i, c in state.items() if c["entity"]}
    assert all(positions[c["entity"]] == tile(i) for i, c in moved.items() if c["entity"])
    updates = list(react(moved, 77, t, True))
    assert updates == list(transport.reactions(moved, 77, t, True, Counter()))
    state = world.apply(updates, SIZE)
    world.audit(state, atoms)
assert directions == {(d, 0) for d in (-3, -1, 1, 3)} | {(0, d) for d in (-3, -1, 1, 3)}

# A temporary departure breaks continuous residence even after return.
# A copy with only seven clocks left is late. Same-tick confirmation
# cannot retroactively qualify a pre-reaction match.
frames = []
pairs = [[] for _ in range(11)]
for tick in range(11):
    nodes = [
        {"entity": "a", "site": 4 if tick == 6 else 0, "type": "AB"},
        {"entity": "b", "site": 1, "type": "CA"},
    ]
    if tick >= 3:
        nodes.append({"entity": "copy", "site": 2, "type": "AB"})
    frames.append((tick, nodes))
pairs[2] = [((0, "AB"), (1, "CA"), "early")]
pairs[3] = [((0, "AB"), (4, "CA"), "child")]
pairs[4] = [((0, "AB"), (1, "CA"), "child2")]
stats = Counter()
with patch("benchmarks.compartments.STEPS", 10):
    diagnostics(frames, pairs, {k: {"tick": 2, "level": 2} for k in ("AB", "CA")}, stats)
assert stats["enrolled"] == 3 and stats["late"] == 1
assert stats["alive"] == 2 and stats["resident"] == 1
assert stats["distinct"] == stats["matched"] == stats["products"] == 2 and stats["together"] == 1
assert decision([0] * 48)["p_upper"] == 1
assert not decision([1] * 5 + [0] * 43)["passed"]
assert decision([1] * 6 + [0] * 42)["passed"]
assert not decision([1] * 8 + [-2] * 2 + [0] * 38)["passed"]
reject(decision, [1] * 47)

receipts = ROOT / "benchmarks/receipts"
old = json.loads((receipts / "transport-s02.json").read_bytes())["rows"]
for arm, bits in CONTROLS.items():
    ref = next(x for x in old if x["key"] == [2103, bits])
    r = trajectory((2103, arm))
    assert all(r[k] == ref[k] for k in (r.keys() & ref.keys()) - {"key"})

path = receipts / "compartments-s03.json"
verify(path)
rows = json.loads(path.read_bytes())["rows"]
reject(summarize, rows[:-1])
reject(summarize, [rows[1], *rows[1:]])
for changes in (
    {"cross": 1},
    {"slots": 0},
    {"initial": "unpaired"},
    {"first_four": 1, "fourth": 0},
    {"resident": 999999},
):
    altered = rows.copy()
    assert rows[4]["key"][1] == "C0"
    altered[4] = {**rows[4], **changes}
    reject(summarize, altered)
