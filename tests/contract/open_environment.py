"""Independent accounting, nested local-time control and failure recovery."""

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
    assert p.returncode == code, (args, p.stderr, p.stdout[-1500:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def trajectory(root, key="loop"):
    return call("inspect", root, "plant/" + key)["attempts"][0]["report"]["runs"][0]


def audit(run):
    # Use the expected command times for this fixture, independently of controller code.
    water, filtered = Q(31), Q(0)
    rain = 0
    assert len(run["exchanges"]) == 16
    for t, event in enumerate(run["exchanges"], 1):
        assert event["tick"] == t
        scheduled = {row["id"]: row for row in event["flows"]}
        if t % 2:
            admitted = t in (1, 5, 7, 11, 13)
            assert scheduled["rain"]["enabled"] is admitted
            rain += 2 * admitted
            water += 2 * admitted
            assert Q(scheduled["rain"]["spent"]) == rain
        if t in (4, 12):
            water -= 1
        if t in (3, 7, 11, 15):
            water -= 2
            filtered += Q(3, 2)
            assert scheduled["filter"]["debit"] == "2" and scheduled["filter"]["credit"] == "3/2"
        if t == 5:
            # The shock uses the prior reserve, excluding rain on this tick.
            assert scheduled["spill"]["debit"] == "25/4"
            water -= Q(25, 4)
        ports = event["ports"]
        assert Q(ports["source/filtered"]) == filtered
        total = Q(ports["source/reserve"]) + Q(ports["source/outlet"])
        for pump in ("fast", "slow"):
            total += Q(ports[pump + "/inlet"]["stock"]) + Q(ports[pump + "/tank"])
        assert total == water
        decision = event["assemblies"]["source"]["decision"]
        if t % 2:
            assert decision is None
        else:
            assert decision["tick"] == t // 2
            assert decision["action"] == ("toggle" if t in (2, 4, 8, 10, 14, 16) else None)
        assert ports["source/enabled"] == (t not in (2, 3, 8, 9, 14, 15))
        assert event["signals"]["fast/enabled"] == (t not in (3, 4, 9, 10, 15, 16))
        assert run["series"]["source/@observer/level"][t] == int(Q(ports["source/reserve"]))
    assert run["inventory"] == {
        "start": {"water": "31", "filtered": "0"},
        "end": {"water": "99/4", "filtered": "6"},
    }
    assert run["balance"] == {
        "water": {"credit": "10", "debit": "65/4", "residual": "0"},
        "filtered": {"credit": "6", "debit": "0", "residual": "0"},
    }


def submit(folder, code=0):
    path.write_text(json.dumps(recipe))
    call("submit", folder, project)
    return call("run", folder, code=code)["tasks"]


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/open-water"
    project = base / "project.json"
    path = base / "recipe.json"
    recipe = json.loads(path.read_text())
    doc = json.loads(project.read_text())
    root = tmp / "reference"
    tasks = submit(root)
    full = trajectory(root)
    suffix = trajectory(root, "suffix")
    audit(full)
    assert full["exchanges"][5:] == suffix["exchanges"]
    assert suffix["budgets"]["rain"] == {"start": "4", "end": "10", "limit": "12"}
    assert suffix["budgets"]["spill"]["start"] == suffix["budgets"]["spill"]["end"] == "25/4"
    assert suffix["balance"]["water"] == {"credit": "6", "debit": "7", "residual": "0"}
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute(
            "SELECT count(*) FROM boundary_flows WHERE attempt=?",
            (tasks["plant/loop"]["selected"],),
        ).fetchone() == (15,)
        assert db.execute("SELECT count(*) FROM nested_decisions").fetchone() == (14,)

    # Declaration order and checkpoint grouping cannot change the physics.
    recipe["flows"] = dict(reversed(list(recipe["flows"].items())))
    recipe["checkpoint_every"] = 4
    doc["tasks"][1]["step"] = 4
    project.write_text(json.dumps(doc))
    other = tmp / "regroup"
    submit(other)
    assert trajectory(other)["exchanges"] == full["exchanges"]
    recipe["checkpoint_every"] = 5
    doc["tasks"][1]["step"] = "latest"
    project.write_text(json.dumps(doc))
    flows = recipe["flows"]
    for field, value, why in (
        ("ratio", "0", "positive"),
        ("to", "source/outlet", "distinct units"),
        ("gate", "fast/cycles", "Boolean"),
        ("ticks", [2, 2], "increasing"),
    ):
        old = flows["filter"]
        flows["filter"] = dict(old, **{field: value})
        path.write_text(json.dumps(recipe))
        assert why in call("plan", project, code=2)
        flows["filter"] = old

    # Four units of the budget have been used by tick five. A restart cannot reuse them.
    flows["rain"]["budget"] = "4"
    limited = submit(tmp / "limited", 1)
    for task in limited.values():
        a = task["attempts"][0]
        assert "flow budget exceeded" in a["reason"] and a["latest_common_step"] == 5
    assert trajectory(tmp / "limited")["exchanges"] is None
    flows["rain"]["budget"] = "12"

    # The three units in the outlet are already reserved for consumers at tick one.
    flows["extra"] = {
        "kind": "sink",
        "ticks": [1],
        "from": "source/outlet",
        "amount": "1",
        "budget": "1",
    }
    overdraft = submit(tmp / "overdraft", 1)
    assert "boundary overdraft" in overdraft["plant/loop"]["attempts"][0]["reason"]
    del flows["extra"]
    flows["rain"]["amount"] = "40"
    flows["rain"]["budget"] = "40"
    capacity = submit(tmp / "capacity", 1)
    assert "boundary capacity" in capacity["plant/loop"]["attempts"][0]["reason"]
    flows["rain"].update(amount="2", budget="12")

    # A controller cannot hide an unregistered inflow in an intervention.
    code = base / "control.py"
    marker = tmp / "once"
    code.write_text(
        code.read_text()
        + f"""
from pathlib import Path
toggle=apply
def apply(world,tick,params):
    marker=Path({str(marker)!r})
    if tick==4 and not marker.exists():
        marker.touch()
        world["reserve"]=str(Fraction(world["reserve"])+1)
    return toggle(world,tick,params)
"""
    )
    fault = tmp / "fault"
    failure = submit(fault, 1)["plant/loop"]["attempts"][0]
    assert "intervention changed" in failure["reason"] and failure["latest_common_step"] == 5
    assert trajectory(fault, "suffix")["exchanges"] == suffix["exchanges"]
    shutil.rmtree(base)
    (root / "catalog.sqlite").unlink()
    call("reindex", root)
    assert trajectory(root) == full
