"""Installed SUB15 lifecycle, suffix reconstruction and enclosing inventory oracle."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    result = subprocess.run([cli, "project", *args], capture_output=True, check=False, timeout=45)
    assert result.returncode == code, (args, result.stderr[-500:], result.stdout[-500:])
    return json.loads(result.stdout) if code != 2 else result.stderr.decode()


def read(path):
    return json.loads(path.read_bytes())


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def check():
    project = tmp / "study"
    descriptor = call("plan", manifest)["tasks"][0]["plugin"]
    call("submit", project, manifest)
    tasks = call("run", project)["tasks"]

    def folder(name):
        return project / "attempts" / tasks["nested/" + name]["selected"] / "result"

    loop = folder("loop")
    start = read(loop / "5.json")["body"]
    following = read(loop / "10.json")["body"]
    saved = start["state"]["subworlds"]
    assert saved == read(folder("suffix") / "5.json")["body"]["state"]["subworlds"]
    assert len(saved["pending"]) == 3 and not saved["closed"]
    assert sum(Q(m["amount"]) for m in saved["pending"].values()) == Q(5, 4)
    assert sum(Q(c["stock"]) for c in saved["active"].values()) == Q(21, 4)
    lineage = saved["lineage"]
    assert lineage["east"]["parents"] == lineage["west"]["parents"] == [lineage["base"]["id"]]
    assert lineage["delta"]["parents"] == [lineage[k]["id"] for k in ("east", "west")]
    assert len({v["id"] for v in lineage.values()}) == 4
    for key in ("lineage", "pending", "active"):
        damaged = deepcopy(start["state"])
        damaged["subworlds"][key].pop(next(iter(saved[key])))
        reject(environment.validate_snapshot, descriptor, damaged)
    damaged = deepcopy(following)
    damaged["exchanges"][1]["subworlds"]["events"].pop()
    reject(environment.verify_interval, descriptor, damaged, 5, 10, start)
    main, child = [read(folder(k) / "outcome.json")["runs"][0] for k in ("loop", "suffix")]
    assert main["exchanges"][5:] == child["exchanges"]
    assert main["subworlds"]["audit"] == {
        "send": 3,
        "cancel": 2,
        "deliver": 1,
        "pending_start": 0,
        "pending_end": 0,
        "residual": "0",
    }
    assert child["subworlds"]["audit"] == dict(main["subworlds"]["audit"], pending_start=3, send=0)
    wrong = deepcopy(child["exchanges"])
    commands = wrong[0]["subworlds"]["events"]
    commands.append(next(e for e in commands if e["action"] == "deliver"))
    reject(environment.subworlds.reconcile, saved, child["subworlds"]["end"], wrong)
    assert child["subworlds"]["start"] == saved
    final = main["subworlds"]["end"]
    assert final == child["subworlds"]["end"] and not final["pending"]
    assert final["active"] == {
        "delta": {"clock": 4, "stock": "1/2"},
        "west": {"clock": 3, "stock": "13/8"},
    }
    assert final["lineage"]["base"]["retired"] == 9
    assert final["lineage"]["east"]["retired"] == 7
    assert final["lineage"]["delta"] == lineage["delta"]
    assert set(final["closed"]) == set(saved["pending"])
    for mid, m in saved["pending"].items():
        assert final["closed"][mid] == ([6, "deliver"] if m["due"] == 6 else [7, "cancel"])
    water = Q(31)
    held = Q(0)
    sent = set()
    resolved = set()
    for t, event in enumerate(main["exchanges"], 1):
        row = event["subworlds"]
        assert Q(row["start"]) == held and row["residual"] == "0"
        for item in row["events"]:
            action = item["action"]
            mid = item["id"]
            if action == "send":
                assert mid not in sent
                sent.add(mid)
            elif action in ("cancel", "deliver"):
                assert mid in sent and mid not in resolved
                resolved.add(mid)
            else:
                held += Q(item["amount"]) * (1 if action == "create" else -1)
        assert Q(row["end"]) == held
        if t in (1, 5, 7, 11, 13):
            water += 2
        if t in (4, 12):
            water -= 1
        if t in (3, 7, 11, 15):
            water -= 2
        if t == 5:
            water -= Q(37, 8)
        p = event["ports"]
        outside = Q(p["source/reserve"]) + Q(p["source/outlet"])
        for k in ("fast", "slow"):
            outside += Q(p[k + "/tank"]) + Q(p[k + "/inlet"]["stock"])
        assert outside + held == water
    assert sent == resolved and len(sent) == 3
    assert (
        main["inventory"]["end"] == child["inventory"]["end"] == {"water": "211/8", "filtered": "6"}
    )
    assert child["inventory"]["start"]["water"] == "219/8"
    call("reindex", project)
    with closing(sqlite3.connect(project / "catalog.sqlite")) as db:
        counts = dict(
            db.execute(
                "SELECT action,count(*) FROM subworld_events WHERE attempt=? GROUP BY action",
                (tasks["nested/loop"]["selected"],),
            )
        )
        assert counts == {
            "create": 4,
            "send": 3,
            "cancel": 2,
            "deliver": 1,
            "retire": 2,
            "advance": 11,
        }, counts
    model = read(recipe)
    for path, value in [
        ("policy", "drop"),
        ("port", "source/enabled"),
        ("worlds.east.parents", ["delta"]),
        ("messages.late.tick", 7),
        ("messages.due.amount", "3"),
        ("messages.due.delay", 0),
    ]:
        wrong = deepcopy(model)
        keys = path.split(".")
        target = wrong["subworlds"]
        for k in keys[:-1]:
            target = target[k]
        target[keys[-1]] = value
        recipe.write_text(json.dumps(wrong))
        call("plan", manifest, code=2)
    # A due rain credit must not fund a birth at the same boundary.
    model["subworlds"]["worlds"]["base"]["amount"] = "29"
    recipe.write_text(json.dumps(model))
    fail = tmp / "overdraft"
    call("submit", fail, manifest)
    stopped = call("run", fail, code=1)["tasks"]["nested/loop"]
    assert stopped["state"] == "failed"
    out = fail / "attempts" / stopped["attempts"][0]["id"] / "result"
    assert (
        not (out / "5.json").exists()
        and not read(out / "0.json")["body"]["state"]["subworlds"]["active"]
    )


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from runtime import environment

    manifest = share / "sdk-templates/open-water/subworld-project.json"
    recipe = manifest.with_name("subworlds.json")
    check()
