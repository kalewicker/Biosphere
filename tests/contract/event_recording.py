"""Durable segment recovery, native H1 suppression and checkpoint windows."""

import json
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime import competition, segments
from runtime.plan import digest, encode

CLI = Path(sys.argv[1]).resolve()
EX = ROOT / "examples"


def call(*args, code=0):
    result = subprocess.run(
        [CLI, *map(str, args)], capture_output=True, text=True, check=False, timeout=60
    )
    assert result.returncode == code, (args, result.stderr, result.stdout[-500:])
    if code == 0 and args[0] == "project":
        return json.loads(result.stdout)
    return result.stderr


def record(name, *opts, code=0):
    return call("project", "record", tmp / name, *opts, code=code)


def at(report, tick):
    result = call("project", "events", report["path"], "--at", tick, "--expect", report["head"])
    return result["segment"]


def kill_writer(plan, dest):
    # Kill inside the final transaction, between the row insertion and the head update.
    script = """
import json,os,signal,sys
from pathlib import Path
from runtime import segments
original=segments.initialize
def hook(db,plan):
    original(db,plan)
    def kill(sql):
        if sql.startswith("UPDATE recording SET status='complete'"):
            os.kill(os.getpid(),signal.SIGKILL)
    db.set_trace_callback(kill)
segments.initialize=hook
segments.persist(Path(sys.argv[1]),json.loads(sys.argv[2]),enumerate([{"events":[]},{"events":[1]}]),10000)
"""
    p = subprocess.run(
        [sys.executable, "-c", script, dest, encode(plan)], cwd=ROOT, check=False, timeout=10
    )
    assert p.returncode == -signal.SIGKILL
    with closing(sqlite3.connect(dest)) as db:
        saved = segments.inspect(db)
        assert saved["last"] == 0 and saved["status"] == "interrupted"
    layers = [{"events": []}, {"events": [1]}]
    resumed = segments.persist(dest, plan, enumerate(layers), 10000)
    clean = segments.persist(tmp / "clean.sqlite", plan, enumerate(layers), 10000)
    assert resumed["status"] == "complete" and resumed["head"] == clean["head"]


with TemporaryDirectory() as directory:
    tmp = Path(directory)
    kill_writer(
        {"format": segments.FORMAT, "start": 0, "through": 1, "checkpoints": {}},
        tmp / "kill.sqlite",
    )
    for name in ("life", "growth", "hypergraph", "gray-scott"):
        call("run", EX / (name + ".yaml"), tmp / name, code=int(name == "growth"))
    edit = ["--suppress", 1, 10, 20]
    report = record("hypergraph", *edit, "--budget-bytes", 1000)
    assert report["status"] == "truncated" and report["last"] == 0
    assert "outside committed" in call("project", "events", report["path"], "--at", 1, code=2)
    final = record("hypergraph", *edit)
    assert final["status"] == "complete" and final["events"] == 3
    assert final["segments"][0] == report["segments"][0]
    assert "digest mismatch" in call(
        "project", "events", final["path"], "--expect", report["head"], code=2
    )
    batch = at(final, 1)
    detail = call("project", "events", final["path"], "--at", 1, "--pair", 10, 30)
    assert detail["control"]["blocked_by"] == [{"edge": 10, "key": [1, 10, 20]}]
    assert detail["treatment"]["blocked_by"] == []
    assert detail["treatment"]["event"]["decision"] == "accept"
    winner = call("project", "events", final["path"], "--at", 1, "--pair", 10, 20)
    assert winner["control"]["blocks"] == [{"edge": 10, "key": [1, 10, 30]}]
    assert "no such" in call(
        "project", "events", final["path"], "--at", 1, "--pair", 20, 10, code=2
    )
    a, b, c = batch["events"]
    assert [r["decision"] for r in batch["events"]] == ["accept", "blocked_left", "accept"]
    assert b["rivals"] == [{"site": 10, "winner": a["id"]}] and not b["writes"]
    assert [w["after"]["value"] for w in a["writes"]] == [[0, 3, 2], [2, 1, 4]]
    assert batch["incidence"][0] == {"left": 10, "node": 2, "outgoing": [20, 30]}
    assert batch["incidence"][1]["outgoing"] == []
    assert [r["causes"] for r in batch["changes"]] == [["suppression"], ["rival"]]
    x, y, z = batch["treatment"]["events"]
    assert x["decision"] == "suppressed" and y["decision"] == "accept" and z == c
    assert [r["applied"] for r in batch["journal"]] == [False, True]
    assert batch["checkpoint"] == final["plan"]["checkpoints"]["1"]
    assert "accepted pair" in record("hypergraph", "--suppress", 1, 10, 30, code=2)
    call("reindex", tmp / "hypergraph")
    assert record("hypergraph", *edit) == final
    forged = deepcopy(batch)
    forged["events"][2]["decision"] = "miss"
    try:
        competition.differences(batch, forged, [1, 10, 20])
    except ValueError as exc:
        assert "unexplained" in str(exc)
    else:
        raise AssertionError("unexplained difference accepted")
    # Two earlier winners can block the same candidate on opposite sides.
    state = competition.initial(
        {
            "initial": {
                "edges": [
                    {"id": i, "nodes": v}
                    for i, v in [
                        (1, [0, 1, 2]),
                        (2, [5, 6, 7]),
                        (3, [2, 3, 7]),
                        (4, [7, 8, 9]),
                        (5, [10, 4, 7]),
                    ]
                ]
            }
        }
    )
    _, trial = competition.arbitrate(state, 1)
    assert [r["site"] for r in trial["events"][2]["rivals"]] == [3, 4]
    assert any(r["decision"] == "blocked_right" for r in trial["events"])
    recipe = (EX / "hypergraph.yaml").read_text().replace("at: 1", "at: 3")
    (tmp / "multi.yaml").write_text(recipe)
    call("run", tmp / "multi.yaml", tmp / "multi")
    multi = record("multi", *edit)
    assert "input" in at(multi, 2)["changes"][0]["causes"]
    assert at(multi, 3)["treatment"] == {"status": "terminated"}
    call("restore", tmp / "multi", 1, tmp / "continued")
    restored = record("continued", "--parent", tmp / "multi", "--suppress", 2, 10, 30)
    assert at(restored, 2)["events"] == at(multi, 2)["events"]
    assert at(restored, 2)["treatment"]["committed"] is False
    assert at(multi, 3)["events"][0]["decision"] == "miss"
    graph = record("growth", "--keep", 5, "--start", 2)
    row = at(graph, 3)
    assert len(row["events"]) == 4 and len(row["events"][0]["draws"]) == 2
    assert all(len(k) == 32 for k in row["events"][0]["births"] + row["events"][0]["deaths"])
    assert row["priority_experiment"]["control"] == row["priority_experiment"]["sham"]
    births = at(record("growth", "--level", "births"), 1)["events"][0]
    assert "reads" not in births and len(births["births"]) == 2
    grid = record("life", "--run", "wall", "--through", 1)
    update = at(grid, 1)["events"][0]
    assert update["reads"].count(None) == 5
    assert update["writes"][0]["before"]["producer"] == at(grid, 0)["events"][0]["id"]
    assert "retained checkpoint" in record("life", "--run", "wall", "--start", 1, code=2)
    call("fork", tmp / "life", EX / "life-fork.json", tmp / "fork")
    fork = record("fork", "--parent", tmp / "life", "--run", "intervention", "--through", 13)
    (change,) = at(fork, 12)["events"]
    assert change["key"] == [12, "set_cell", 37] and change["deaths"]
    field = record("gray-scott", "--start", 4, "--through", 5)
    assert len(at(field, 4)["boundary"]) == 63
    assert len(at(field, 5)["events"][0]["reads"]) == 5
    # A damaged body fails offline checks. Resealing also fails against a new replay.
    with closing(sqlite3.connect(final["path"])) as db:
        db.execute("UPDATE segments SET body=? WHERE tick=1", (encode(forged),))
        db.commit()
        assert "invalid event segment" in call("project", "events", final["path"], code=2)
        db.execute("UPDATE segments SET sha256=? WHERE tick=1", (digest(forged),))
        db.execute("UPDATE recording SET head=?", (digest(forged),))
        db.commit()
    assert "prefix changed" in record("hypergraph", *edit, code=2)
