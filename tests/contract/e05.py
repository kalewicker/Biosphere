"""E05 · Independent Life oracle, matched cell commands and isolated replay."""
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile

CLI = Path(sys.argv[1])
BACKEND = sys.argv[2]
ROOT = Path(__file__).resolve().parents[2]
VIEW = ROOT / "apps/viewer/view.py"
PLAN = ROOT / "examples/life-fork.json"
ORACLE = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())["torus"]


def call(*args, code=0):
    p = subprocess.run([CLI, *map(str, args)], capture_output=True, text=True, timeout=45)
    assert p.returncode == code, (args, p.stdout, p.stderr)
    return p.stderr


def read(path):
    return json.loads(path.read_bytes())


def summary(folder):
    return read(folder / "reports/summary.json")


def fingerprints(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


def step(live):
    result = set()
    for y in range(9):
        for x in range(11):
            neighbors = sum(((x+dx) % 11, (y+dy) % 9) in live
                            for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
            if neighbors == 3 or (neighbors == 2 and (x, y) in live):
                result.add((x, y))
    return result


def snapshot(tick, live):
    return struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, 1, tick) + bytes(
        (x, y) in live for y in range(9) for x in range(11))


def check(folder, plan):
    doc = summary(folder)
    assert doc["completed"] == doc["planned"] == 3
    assert len({r["run_id"] for r in doc["runs"]}) == 3
    assert len({a["attempt_id"] for a in doc["attempts"]}) == 3
    assert doc["fork"]["plan"] == plan
    t, x, y = (plan[k] for k in ("tick", "x", "y"))
    start = set(map(tuple, ORACLE[t]))
    assert int((x, y) in start) == plan["expected"]
    for i, role in enumerate(("control", "sham", "intervention")):
        row, trace = doc["runs"][i], doc["life"][i]
        assert row["treatment"] == role and row["seed"] == 17
        assert trace["backend"] == BACKEND and trace["dispatches"] == 48-t
        assert trace["placement"]["count_backend"] == BACKEND
        path = folder / row["source"]
        assert (path / "restore.life").read_bytes() == snapshot(t, start)
        journal = read(path / "output/journal.json")
        assert journal == trace["journal"] and journal["role"] == role
        assert journal["attempt_id"] == doc["attempts"][i]["attempt_id"]
        assert journal["parent_campaign"] == doc["restore"]["parent"]
        assert journal["parent_run"] == doc["restore"]["parent_run"]
        assert journal["tick"] == t and journal["next_update"] == t+1
        value = plan["value"] if i == 2 else plan["expected"]
        assert journal["commands"] == ([] if i == 0 else [
            dict(operation="set_cell", x=x, y=y, old=plan["expected"], new=value)])
        live = start.copy()
        if i == 2:
            live.symmetric_difference_update({(x, y)})
        for phase, sites in [("pre_intervention", start), ("post_intervention", live)]:
            assert journal[phase] == dict(tick=t, live_count=len(sites),
                                          sha256=hashlib.sha256(snapshot(t, sites)).hexdigest())
        distances = []
        for tick in range(t, 49):
            raw = (path / f"output/{tick}.life").read_bytes()
            assert raw == snapshot(tick, live), (role, tick)
            assert trace["counts"][tick-t] == len(live)
            distances.append(len(live ^ set(map(tuple, ORACLE[tick]))))
            live = step(live)
        if i < 2:
            assert not any(distances)
        else:
            assert distances == doc["comparison"]["changed_sites"]
    assert doc["comparison"]["first_frame_difference"] == t
    assert doc["comparison"]["first_count_difference"] == t
    assert doc["comparison"]["sham_matches_control"] and doc["comparison"]["control_matches_parent"]
    return doc


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    recipe = tmp / "life.yaml"
    recipe.write_text((ROOT / "examples/life.yaml").read_text().replace("backend: cpu", f"backend: {BACKEND}"))
    parent, fork, replay = tmp / "parent", tmp / "fork", tmp / "replay"
    call("run", recipe, parent)
    original = fingerprints(parent)
    plan = read(PLAN)
    call("fork", parent, PLAN, fork)
    doc = check(fork, plan)
    assert [r["value"] for r in doc["runs"]] == [5, 5, 6]
    assert doc["comparison"]["parent_grids_checked"] == 10
    assert doc["comparison"]["changed_sites"][-1] == 9
    call("reindex", fork)
    assert summary(fork) == doc
    with sqlite3.connect(fork / "catalog.sqlite") as db:
        assert db.execute("select role,json_array_length(commands),pre_sha256=post_sha256 "
                          "from branches order by role").fetchall() == [
            ("control", 0, 1), ("intervention", 1, 0), ("sham", 1, 1)]
    db.close()
    page = tmp / "fork.html"
    subprocess.run([sys.executable, VIEW, fork, page], check=True)
    assert json.loads(page.read_text(encoding="utf-8").split('type="application/json">')[1].split("</script>")[0])["fork"] == plan
    other = tmp / "other.json"
    last = dict(plan, x=10, y=8, expected=0, value=1)
    other.write_text(json.dumps(last))
    call("fork", parent, other, tmp / "corner")
    corner = check(tmp / "corner", last)
    assert corner["study_sha256"] != doc["study_sha256"]
    for change, message in [({"expected": 0, "value": 1}, "precondition"), ({"tick": 4}, "checkpoint"),
                            ({"x": 11}, "outside"), ({"tick": 48}, "final tick"),
                            ({"value": 1}, "binary"), ({"seed": 42}, "unknown parent"),
                            ({"y": 3.2}, "invalid y"), ({"operation": "other"}, "set_cell")]:
        other.write_text(json.dumps(dict(plan, **change)))
        assert message in call("fork", parent, other, tmp / "invalid", code=2)
        assert not (tmp / "invalid").exists()
    assert fingerprints(parent) == original
    parent.rename(tmp / "offline")
    saved = fingerprints(fork)
    call("replay", fork, replay)
    again = check(replay, plan)
    assert again["replay_verified"] and again["restore"]["replay_of"] == doc["campaign_id"]
    assert again["campaign_id"] != doc["campaign_id"] and again["study_sha256"] == doc["study_sha256"]
    assert fingerprints(fork) == saved
    journal = fork / doc["runs"][2]["source"] / "output/journal.json"
    journal.write_text("{}")
    assert "journal mismatch" in call("reindex", fork, code=2)
    assert "journal mismatch" in call("replay", fork, tmp / "bad", code=2)
    assert not (tmp / "bad").exists()
    # Compare every sham frame directly with a dense parent, including the fork tick.
    dense, branches = tmp / "dense", tmp / "dense-fork"
    recipe.write_text(recipe.read_text().replace("every: 4, reducer: snapshot", "every: 1, reducer: snapshot"))
    call("run", recipe, dense)
    call("fork", dense, PLAN, branches)
    matched = check(branches, plan)
    assert matched["comparison"]["parent_grids_checked"] == 37
    source = next(r for r in summary(dense)["runs"] if r["run_id"] == matched["restore"]["parent_run"])
    sham = matched["runs"][1]
    assert source["run_id"] != sham["run_id"]
    for tick in range(plan["tick"], 49):
        frame = f"output/{tick}.life"
        assert (dense / source["source"] / frame).read_bytes() == (branches / sham["source"] / frame).read_bytes()

    receipt = dict(test="E05", backend=BACKEND, plan=plan, comparison=doc["comparison"],
                   final_counts=[r["value"] for r in doc["runs"]],
                   final_sha256=[t["sha256"]["48"] for t in doc["life"]],
                   placement=doc["life"][2]["placement"], worker_sha256=doc["attempts"][0]["binary_sha256"],
                   frames_per_arm=37, replay_verified=again["replay_verified"])
    (CLI.parent / f"fork-e05-{BACKEND}.json").write_text(json.dumps(receipt, indent=2, sort_keys=True)+"\n")
