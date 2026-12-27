"""Installed multi-clock studies, independent water accounting and failed exchanges."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, check=False, timeout=45
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-1000:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def trajectory(root, key="loop"):
    return call("inspect", root, "water/" + key)["attempts"][0]["report"]["runs"][0]


def audit(run):
    reserve, outlet = 12, 3
    inlet = [Q(0), Q(0)]
    tank = [Q(0), Q(0)]
    enabled = True
    keys = ("fast", "slow")
    assert len(run["exchanges"]) == 24
    for t, event in enumerate(run["exchanges"], 1):
        assert event["tick"] == t
        assert event["clocks"] == {"source": t, "fast": t // 2, "slow": t // 3}
        expected = [[t, 0, "settle", t]]
        if t % 2 == 0:
            expected.append([t, 1, "fast", t // 2])
        if t % 3 == 0:
            expected.append([t, 1, "slow", t // 3])
        expected.extend([[t, 1, "source", t], [t, 2, "commit", t]])
        assert event["events"] == expected
        demand = [min(2, 4 - x) if enabled else 0 for x in inlet]
        enabled = reserve + outlet > 0
        assert event["signals"] == {
            "fast/enabled": enabled,
            "slow/enabled": enabled,
            "source/left": demand[0] > 0,
            "source/right": demand[1] > 0,
        }
        release = min(2, reserve) if any(demand) else 0
        supply = min(outlet, sum(demand))
        reserve -= release
        outlet += release - supply
        ports = event["ports"]
        assert Q(ports["source/reserve"]) == reserve and Q(ports["source/outlet"]) == outlet
        assert len(event["transfers"]) == 2
        for i, key in enumerate(keys):
            row = event["transfers"][i]
            assert row["source"] == "source/outlet" and row["target"] == key + "/inlet"
            assert Q(row["requested"]) == demand[i]
            amount = Q(supply * demand[i], sum(demand)) if sum(demand) else 0
            assert Q(row["accepted"]) == amount
            inlet[i] += amount
            if t % (2 + i) == 0:
                moved = min(inlet[i], 1)
                tank[i] += moved
                inlet[i] -= moved
            assert Q(ports[key + "/inlet"]["stock"]) == inlet[i]
            assert Q(ports[key + "/tank"]) == tank[i]
        assert sum(inlet) + sum(tank) + reserve + outlet == 15
    assert tank == [8, 7]


def save():
    project.write_text(json.dumps(doc))
    recipe.write_text(json.dumps(config))


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/environment"
    project = base / "project.json"
    recipe = base / "recipe.json"
    doc = json.loads(project.read_text())
    config = json.loads(recipe.read_text())
    found = call("discover", *[base / x for x in doc["extensions"]], "--kind", "coupler")
    assert [x["id"] for x in found] == ["water.intake", "water.valve"]
    plan = call("plan", project)["tasks"][0]
    assert plan["host_mib"] == 256
    assert plan["plugin"]["clock"]["order"] == [
        "logical_time",
        "phase",
        "process_id",
        "event_sequence",
    ]
    root = tmp / "control"
    call("submit", root, project)
    result = call("run", root)["tasks"]["water/loop"]
    full = trajectory(root)
    audit(full)
    assert full["inventory"] == {"start": {"water": "15"}, "end": {"water": "15"}}
    assert "exchanges × 24" in (root / "reports/summary.md").read_text()
    suffix = trajectory(root, "suffix")
    assert suffix["initial_ports"] == full["exchanges"][4]["ports"]
    assert suffix["exchanges"] == full["exchanges"][5:]
    assert suffix["series"] == {k: v[5:] for k, v in full["series"].items()}
    out = root / "attempts" / result["selected"] / "result"
    saved = json.loads((out / "5.json").read_bytes())["body"]["state"]["queue"]
    assert saved["last"] == [5, 2, "commit", 5]
    assert saved["pending"] == suffix["exchanges"][0]["events"]
    assert json.loads((out / "24.json").read_bytes())["body"]["state"]["queue"]["pending"] == []
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM transfers").fetchone() == (86,)
        assert db.execute("SELECT count(*) FROM exchanges").fetchone() == (43,)

    nodes = doc["tasks"][0]["plugin"]["environment"]
    doc["tasks"][0]["plugin"]["environment"] = dict(reversed(list(nodes.items())))
    config["links"] = dict(reversed(list(config["links"].items())))
    save()
    assert call("plan", project)["tasks"][0]["experiment"] == plan["experiment"]
    config["checkpoint_every"] = 4
    doc["tasks"][1]["step"] = 4
    save()
    other = tmp / "cadence"
    call("submit", other, project)
    call("run", other)
    assert trajectory(other)["exchanges"] == full["exchanges"]
    config["checkpoint_every"] = 5
    doc["tasks"][1]["step"] = "latest"
    config["links"]["fast/enabled"] = "source/outlet"
    save()
    assert "type or unit mismatch" in call("plan", project, code=2)
    config["links"]["fast/enabled"] = "source/enabled"
    save()
    port = base / "intake.json"
    descriptor = json.loads(port.read_text())
    descriptor["ports"]["inputs"]["inlet"]["unit"] = "joule"
    port.write_text(json.dumps(descriptor))
    assert "type or unit mismatch" in call("plan", project, code=2)
    descriptor["ports"]["inputs"]["inlet"]["unit"] = "water"
    port.write_text(json.dumps(descriptor))

    # One pump creates water at its third local step. Roll back the whole interval.
    pump = base / "pump.py"
    marker = tmp / "once"
    pump.write_text(
        pump.read_text()
        + f"""
from pathlib import Path
original=advance
def advance(state,tick,config):
    state=original(state,tick,config)
    marker=Path({str(marker)!r})
    if tick==3 and not marker.exists():
        marker.touch()
        state["tank"]=str(Fraction(state["tank"])+1)
    return state
"""
    )
    failed = tmp / "failure"
    call("submit", failed, project)
    attempt = call("run", failed, code=1)["tasks"]["water/loop"]["attempts"][0]
    assert "engine resource imbalance" in attempt["reason"] and attempt["latest_common_step"] == 5
    assert trajectory(failed)["exchanges"] is None
    assert trajectory(failed, "suffix")["exchanges"] == suffix["exchanges"]
    assert not (failed / "attempts" / attempt["id"] / "result/10.json").exists()
    with closing(sqlite3.connect(failed / "catalog.sqlite")) as db:
        assert db.execute(
            "SELECT count(*) FROM transfers WHERE attempt=?", (attempt["id"],)
        ).fetchone() == (0,)
    intake = base / "intake.py"
    original = intake.read_text()
    for key, change, reason in (
        ("credit", original.replace('+ Fraction(deltas["inlet"])', "+ 1"), "exact settlement"),
        ("capacity", original.replace("str(request)", '"5"'), "capacity exceeded"),
        ("type", original.replace("request > 0", "1"), "Boolean signal"),
    ):
        intake.write_text(change)
        fault = tmp / key
        call("submit", fault, project)
        attempt = call("run", fault, code=1)["tasks"]["water/loop"]["attempts"][0]
        assert reason in attempt["reason"], attempt
    shutil.rmtree(base)
    (out / "reports/summary.json").unlink()
    call("reindex", root)
    assert trajectory(root) == full
    (out / "5.json").write_text("{}")
    assert "changed evidence" in call("reindex", root, code=2)
