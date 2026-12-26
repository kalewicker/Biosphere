"""Blind reconstruction, calibration failures and isolated substrates."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engines.assembler.world import TICKS, joiner, maker, simulate
from runtime.assembler import detect, score
from runtime.plan import digest

CLI = Path(sys.argv[1]).resolve()


def run(*args, code=0):
    p = subprocess.run(
        [CLI, "project", "assembler", *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert p.returncode == code, (p.stderr, p.stdout[:500])
    if code != 2:
        return json.loads(p.stdout)


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("bad input accepted")


history, truth = simulate("intact", 41, 1)
assert all(set(e) == {"id", "key", "reads", "rivals", "output"} for frame in history for e in frame)
assert all(set(p) == {"producer"} for frame in history for e in frame for p in e["reads"])
assert not any(e["key"][1] == "join" for frame in history[:3] for e in frame)
assert any(e["key"][1] == "join" for e in history[3])
for item in truth["items"].values():
    if item["parents"]:
        a, b = [truth["items"][p] for p in item["parents"]]
        assert a["kind"] != b["kind"]
        assert a["level"] == b["level"] == item["level"] - 1
        assert a["end"] == b["end"] == item["born"]
        assert item["kind"] == digest(["pair", *sorted((a["kind"], b["kind"]))])
    else:
        assert item["level"] == 0

observed = detect(history, 2)
assert score(truth, observed, 2)["passed"]
child = next(k for k, parents in observed["parents"].items() if parents)
observed["parents"][child].pop()
observed["depths"][child] += 1
kind = next(
    k for k, v in observed["types"].items() if v["confirmation"] and v["confirmation"]["novel"]
)
observed["types"][kind]["confirmation"]["novel"] = False
bad = score(truth, observed, 2)
assert not bad["passed"] and all(c["errors"] == 1 for c in bad["comparisons"].values())
reject(detect, history[:-1], 2)
history[0].append(history[0][0])
reject(detect, history, 2)

# A genuinely independent input stream feeds the receiving substrate.
batch = tuple(maker(73, 0))
reject(joiner, 41, 1, [(batch[0], batch[0])])
reject(joiner, 41, 1, [batch])
stream = [batch] + [()] * TICKS
events, ledger = joiner(41, 1, stream)
assert ledger["counters"]["transferred"] == 4 and ledger["counters"]["join"] > 0
# One product dies at tick 5, just before it could qualify in that census.
short = detect(events, 2)
assert score(ledger, short, 2)["passed"]
assert short["reuse_depth"]["types_per_level"] == {"0": 4, "1": 1}
assert short["persistent_novelty"] == 1
assert detect(events, 1)["persistent_novelty"] == 2

# Remove each consumed atom independently. Check product type as well as ID.
target = next(e for frame in events for e in frame if e["key"][1] == "join")
for read in target["reads"]:
    remaining = tuple(t for t in batch if t.identity != read["producer"])
    without, _ = joiner(41, 1, [remaining] + [()] * TICKS)
    assert all(e["output"] != target["output"] for frame in without for e in frame)
reject(joiner, 41, 1, stream + [()])

# Four atoms, no further input. Two joins at 3, one join at 6, decay at 17.
tree, _ = joiner(42, 1, [tuple(maker(42, 0))] + [()] * TICKS)
balanced = detect(tree, 2)
assert balanced["reuse_depth"]["types_per_level"] == {"0": 4, "1": 2, "2": 1}
assert balanced["persistent_novelty"] == 3
assert [e["key"] for e in balanced["causal_depth"]["witness"]] == [
    [0, "init"],
    [3, "join"],
    [6, "join"],
    [17, "decay"],
]
assert [len(row["retained_novel"]) for row in balanced["timeline"][:9]] == [
    0,
    0,
    0,
    0,
    0,
    2,
    0,
    0,
    1,
]

with TemporaryDirectory() as tmp:
    path = Path(tmp) / "panel.json"
    summary = run("--export", path)
    panel = json.loads(path.read_text())
    assert panel.pop("digest") == summary["digest"] == digest(panel)
    assert all(panel["checks"].values()) and len(panel["trials"]) == 72
    assert panel["mean_maximum"] == [0, 17 / 6, 28 / 6, 32 / 6]
    for row in panel["trials"]:
        assert row["passed"]
        if row["world"] == "population":
            assert row["counters"]["peak"] <= 12
        if row["world"] == "types":
            assert sum(row["types_per_level"].values()) <= 10
        if row["world"] == "joiner":
            assert row["measured_maximum"] is None
    run("--world", "timer", "--export", path, code=2)
    assert json.loads(path.read_text())["digest"] == summary["digest"]
    run("--world", "timer", "--probability", "nan", code=2)
    run("--seed", 99, code=2)
    timer = run("--world", "timer")
    normal = simulate("intact", 41, 1)[0]
    assert timer["events"][:16] == normal[:16]
    assert not any(e["key"][1] == "join" for frame in timer["events"][16:] for e in frame)
    assert digest(detect(timer["events"], 2)) == timer["measurement_digest"]
    # An intentionally poorly matched instrument must fail with evidence.
    result = run("--world", "intact", "--survival", 4, code=1)
    assert result["true_maximum"] == 5 and result["measured_maximum"] == 1
    assert result["comparisons"]["confirmations"]["errors"] == 14
