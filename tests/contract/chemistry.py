"""Spatial chemistry invariants, trace replay, controls and campaign integration."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engines.chemistry import world
from runtime import chemistry, segments
from runtime.plan import digest

CLI = Path(sys.argv[1]).resolve()


def run(*args, code=0):
    p = subprocess.run(
        [CLI, "project", *map(str, args)], capture_output=True, text=True, timeout=90, check=False
    )
    assert p.returncode == code, (p.stderr, p.stdout[-400:])
    if not code:
        return json.loads(p.stdout)


# On the first horizontal pair AB + C becomes ABC + vacancy, releasing one heat.
a, b, c = "A0", "B1", "C2"
state = {
    i: {"site": i, "producer": str(i), "entity": None, "atoms": [], "heat": 0} for i in range(16)
}
state[0].update(atoms=[a, b], entity="left", heat=1)
state[1].update(atoms=[c], entity="right")
before = json.dumps(state)
events = list(world.update(state, 4, 1, 1))
assert json.dumps(state) == before
step = events[0]
assert step["reads"] == [state[0], state[1]] and step["deaths"] == ["left", "right"]
assert step["births"] == [digest(["chain", step["id"], 0])]
after = world.apply(events, 16)
assert after[0]["atoms"] == [a, b, c] and after[0]["heat"] == 2
assert not after[1]["atoms"] and after[1]["entity"] is None
assert world.audit(after, [a, b, c]) == {
    "atoms": 3,
    "chains": 1,
    "bonds": 2,
    "heat": 2,
    "energy": 3,
    "species": {"A": 1, "B": 1, "C": 1},
}
assert world.reaction([a, b, c], [], 2, 2) == ([a, b], [c], 1, "cleave")
assert world.reaction([a, b, c], [], 0, 2) == ([], [a, b, c], 0, "hop")
assert world.reaction([a], ["A1"], 0, 0) == ([a], ["A1"], 0, "blocked")
state[15].update(atoms=["C9"], entity="unrelated")
assert next(world.update(state, 4, 1, 1)) == step

for side in (2, 4, 8, 12):
    for tick in range(1, 25):
        pairs = list(world.edges(side, 99, tick))
        assert sorted(x for edge in pairs for x in edge) == list(range(side**2))
        for i, j in pairs:
            x, y = divmod(i, side)
            u, v = divmod(j, side)
            assert min(abs(x - u), side - abs(x - u)) + min(abs(y - v), side - abs(y - v)) == 1

for shuffled in (False, True):
    for stock in (0, 1, 36, 64):
        config = world.parameters(902, 8, stock, 48, shuffled)
        live = set()
        for tick, layer in world.layers(config):
            ops = layer["events"]
            mix = [e for e in ops if e["key"][1] == "shuffle"]
            assert len(mix) == (64 if shuffled and tick else 0)
            if mix:
                assert sorted(e["reads"][0]["site"] for e in mix) == list(range(64))
                for e in mix:
                    src, dst = e["reads"]
                    cell = e["writes"][0]["after"]
                    assert cell["entity"] == src["entity"] and cell["atoms"] == src["atoms"]
                    assert cell["site"] == dst["site"] and cell["heat"] == dst["heat"]
                    assert not e["births"] and not e["deaths"]
            for e in ops:
                for k in e["deaths"]:
                    live.remove(k)
                assert live.isdisjoint(e["births"])
                live.update(e["births"])
            cells = [w["after"] for e in ops if e["key"][1] != "shuffle" for w in e["writes"]]
            assert live == {s["entity"] for s in cells if s["entity"]}
            inventory = sorted(atom for s in cells for atom in s["atoms"])
            if not tick:
                initial = inventory
            assert inventory == initial and len(set(inventory)) == stock
            assert sum(s["heat"] for s in cells) + len(live) == stock
            assert layer["ledger"]["bonds"] == stock - len(live)

with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    trace = folder / "chains.sqlite"
    args = ["chemistry", "--seed", 901, "--shuffled"]
    run("chemistry", "--seed", 4, "--side", 3, code=2)
    run("chemistry", "--seed", 4, "--stock", 65, code=2)
    run("chemistry", "--shuffled", code=2)
    empty = run(*args, "--stock", 0)
    assert empty["persistent_novelty"] == 0 and empty["reuse_depth"]["maximum"] is None
    assert all(v["energy"] == v["atoms"] == v["heat"] == 0 for v in empty["ledger"])
    p = world.parameters(901, 8, 36, 48, True)
    partial = segments.persist(trace, chemistry.plan(p), world.layers(p), 150000)
    assert partial["status"] == "truncated" and partial["last"] is not None
    run("complexity", trace, code=2)
    result = run(*args, "--record", trace)
    assert result == run(*args) == run(*args, "--record", trace)
    run("chemistry", "--seed", 902, "--record", trace, code=2)
    assert run("events", trace, "--at", 3)["segment"]["ledger"] == result["ledger"][3]
    measured = run("complexity", trace, "--expect", result["head"])
    assert measured["reuse_depth"] == result["reuse_depth"]
    assert measured["persistent_novelty"] == result["persistent_novelty"]
    assert measured["causal_depth"]["maximum"] == 96
    assert any(t["merge"] for t in measured["tracks"]) and any(
        t["split"] for t in measured["tracks"]
    )
    assert all(len(n["parts"]) in (0, 2) for n in measured["observations"])
    # A re-sealed final segment still has to match deterministic replay.
    with closing(sqlite3.connect(trace)) as db:
        last = run("events", trace, "--at", 48)["segment"]
        last["ledger"]["heat"] += 1
        seal = digest(last)
        db.execute(
            "UPDATE segments SET body=?,sha256=? WHERE tick=48",
            (json.dumps(last, sort_keys=True, separators=(",", ":")), seal),
        )
        db.execute("UPDATE recording SET head=?", (seal,))
        db.commit()
    assert run("events", trace)["head"] == seal
    run("complexity", trace, code=2)
    export = folder / "panel.json"
    summary = run("chemistry", "--export", export)
    panel = json.loads(export.read_bytes())
    assert panel.pop("digest") == digest(panel) == summary["digest"]
    assert len(panel["pairs"]) == 6 and chemistry.report(panel["pairs"][0]["shuffled"]) == result
    for row in panel["pairs"]:
        assert row["local"]["initial"] == row["shuffled"]["initial"]
        assert row["local"]["computational_depth"] == 48
        assert row["shuffled"]["operations"]["shuffle"] == 48 * 64
    run("chemistry", "--export", export, code=2)
    root = folder / "project"
    run("submit", root, ROOT / "examples/chemistry.json")
    task = run("run", root)["tasks"]["spatial/contrast"]
    assert task["state"] == "completed"
    report = root / "attempts" / task["attempts"][0]["id"] / "result/report.json"
    assert report.read_bytes() == export.read_bytes()
