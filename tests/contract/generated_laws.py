"""Installed generated-law ancestry, admission and continuation."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, timeout=45, check=False
    )
    assert p.returncode == 0, (args, p.stderr, p.stdout[-500:])
    return json.loads(p.stdout)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected rejection")


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime import environment, mixed

    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/environment"
    project = base / "generated-project.json"
    plugin = call("plan", project)["tasks"][0]["plugin"]
    spec = plugin["mixed"]
    root = tmp / "run"
    call("submit", root, project)
    result = call("run", root)["tasks"]["generated/loop"]

    def trace(key):
        return call("inspect", root, "generated/" + key)["attempts"][0]["report"]["runs"][0]

    run = trace("loop")
    suffix = trace("suffix")
    events = run["exchanges"]
    assert suffix["exchanges"] == events[5:]
    reg = run["rule_registry"]
    assert reg == suffix["rule_registry"]
    assert [e["mixed"]["values"]["charge"] for e in events] == [1, 2, 3, 4, 7, 13, 17, 19, 20, 21]
    assert [e["tick"] for e in events if "boost" in e["mixed"]["inheritance"]["active"]] == [
        5,
        6,
        7,
    ]
    assert reg["evaluations"] == {"pulse": 10, "silence": 10, "boost": 3, "heir": 3, "twin": 1}
    versions = reg["versions"]
    decisions = {r["law"]: r for r in reg["journal"]}
    assert {k: r["reason"] for k, r in decisions.items() if not r["accepted"]} == {
        "early": "parent inactive",
        "expired": "parent inactive",
        "invalid": "invalid mixed probability",
        "wider": "scope expansion",
        "denied": "receiver write denied",
        "unsafe": "forbidden mutation",
    }
    for key, parent in (("heir", "boost"), ("boost", "pulse"), ("twin", "pulse")):
        child = versions[key]
        row = decisions[key]["creator_row"]
        assert child["parent"] == versions[parent]["id"] == row["version"]
        assert child["creator"] == row["event"] and child["owner"] == "fast"
        assert row in events[child["created"] - 1]["mixed"]["laws"]
    assert versions["boost"]["program_sha256"] == versions["twin"]["program_sha256"]
    assert versions["boost"]["id"] != versions["twin"]["id"]
    assert versions["heir"]["program"]["bias"] == 1
    out = root / "attempts" / result["selected"] / "result"

    def body(t):
        return json.loads((out / f"{t}.json").read_bytes())["body"]

    previous, reply = body(5), body(10)
    environment.verify_interval(plugin, reply, 5, 10, previous)
    for fault in ("parent", "expiry", "journal", "evaluations", "sensors"):
        bad = deepcopy(previous["state"])
        registry = bad["mixed"]["registry"]
        if fault in ("parent", "expiry"):
            registry["versions"]["boost"][fault] = 0
        elif fault == "journal":
            registry["journal"][0]["accepted"] = False
        elif fault == "evaluations":
            registry["evaluations"]["pulse"] = 0
        else:
            registry["sensors"].pop()
        rejects(environment.validate_snapshot, plugin, bad)
    reply["exchanges"][1]["mixed"]["inheritance"]["active"].remove("boost")
    rejects(environment.verify_interval, plugin, reply, 5, 10, previous)
    call("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*),sum(accepted) FROM rule_proposals").fetchone() == (18, 6)

    def simulate(cfg):
        mixed.validate(cfg, plugin["ports"], 10)
        state = mixed.initial(cfg)
        for t in range(1, 11):
            frozen = deepcopy(state)
            result, _, _ = mixed.advance(
                cfg, state, {"source/enabled": True}, {"fast/enabled": True}, t
            )
            assert frozen == state
            state = result
        mixed.check(cfg, state, 10)
        return state["registry"]

    for field, n, reason in (
        ("versions", 2, "registry limit"),
        ("proposals", 1, "proposal limit"),
        ("offspring", 1, "offspring limit"),
        ("program_bytes", 320, "program storage limit"),
    ):
        cfg = deepcopy(spec)
        cfg["inheritance"]["limits"][field] = n
        assert any(r.get("reason") == reason for r in simulate(cfg)["journal"])
    for field in ("evaluations", "per_law"):
        cfg = deepcopy(spec)
        cfg["inheritance"]["limits"][field] = 2
        current = simulate(cfg)
        assert sum(current["evaluations"].values()) == (2 if field == "evaluations" else 4)
        assert all(r["reason"] == "creator did not commit" for r in current["journal"])
    cfg = deepcopy(spec)
    cfg["inheritance"]["authority"]["fast"]["effects"] = []
    assert simulate(cfg)["journal"][0]["reason"] == "receiver effect denied"
    cfg["inheritance"]["limits"]["complexity"] = 4
    rejects(simulate, cfg)
    cfg = deepcopy(spec)
    commands = cfg["inheritance"]["proposals"]
    cfg["inheritance"]["proposals"] = dict(reversed(commands.items()))
    assert simulate(cfg) == simulate(spec)

    # A period-two child samples relative to its birth, including across a restore.
    cfg = deepcopy(spec)
    cfg["laws"]["silence"].update(period=2, sampling="mean")
    jump = dict(commands["invalid"], tick=3, value=1, lifetime=4)
    cfg["inheritance"]["proposals"] = {"jump": jump}
    mixed.validate(cfg, plugin["ports"], 10)
    state = mixed.initial(cfg)
    for tick in range(1, 8):
        state, _, event = mixed.advance(
            cfg, state, {"source/enabled": tick % 2 == 0}, {"fast/enabled": True}, tick
        )
        if tick == 4:
            state = json.loads(json.dumps(state))
            mixed.check(cfg, state, tick)
            assert state["sums"]["jump"] == 1
        rows = [r for r in event["laws"] if r["law"] == "jump"]
        if tick in (5, 7):
            assert rows[0]["sample"] == 0.5 and rows[0]["status"] == "accepted"
            assert rows[0]["sequence"] == (tick - 3) // 2
        else:
            assert not rows
        assert state["values"]["drive"] == (9 if tick >= 5 else 1)
    mixed.check(cfg, state, 7)
