"""Installed MET08 origin accounting, shared ancestry and exact open inventories."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(*args):
    return json.loads(subprocess.check_output([cli, "project", *args], timeout=15))


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import agents, ecology, population
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    source = share / "examples/ecology.json"
    doc = json.loads(source.read_text())
    initial = doc["initial"]
    step = doc["steps"][0]
    spec = step["ecology"]
    history = invoke("population", source)
    saved = tmp / "history.json"
    saved.write_text(json.dumps(history))
    child = digest(["agents.birth.v1", "a", 1])
    immigrant = digest(["agents.arrival.v1", 1, "north", "one"])
    report = invoke("ecology", saved, "--sample", "a", child, immigrant)
    assert report["founders"] == 5 and report["closing"] == 9
    assert report["totals"] == {
        "births": 3,
        "immigration": 2,
        "mergers": 0,
        "deaths": 1,
        "live_transfers": 1,
        "birth_transfers": 0,
        "rejected": 0,
    }
    assert report["reproduction"] == {
        "eligible": 4,
        "births": 3,
        "per_opportunity": "3/4",
        "unmeasured_ticks": [],
    }
    assert report["ancestry"]["sample"] == {"members": 3, "links": 1, "fraction": "1/3"}
    assert report["ancestry"]["full"] == {"members": 10, "links": 3, "fraction": "1"}
    assert report["timeline"][0]["turnover"] == "3/7"
    assert history["frames"][0]["ecology"]["inventory"] == {
        "opening": "10",
        "closing": "14",
        "input": "4",
        "residual": "0",
    }
    actors = agents.roster(history["checkpoint"]["state"]["agents"])
    assert actors["a"]["genome"]["data"] == "ADA" and actors[child]["genome"]["data"] == "AA"
    assert history["summary"]["individuals"][immigrant]["parents"] == []
    assert history["summary"]["individuals"]["d"]["living_descendants"] == 0
    reject(ecology.audit, history, ["missing"])
    reject(ecology.audit, history, ["a", "a"])
    bad = deepcopy(history)
    bad["frames"][0]["ecology"]["inventory"]["input"] = "5"
    reject(ecology.audit, bad)

    # Exchange simultaneously in both directions. Neither recipient reads a prior edit.
    exchange = deepcopy(step)
    exchange["ecology"]["transfers"].append(
        {"donor": "a", "recipient": "d", "at": 0, "start": 1, "length": 1}
    )
    reciprocal = population.history(initial, [exchange])
    assert (
        agents.roster(reciprocal["checkpoint"]["state"]["agents"])["d"]["genome"]["data"] == "ADD"
    )
    for key in ("arrivals", "transfers", "eligible"):
        exchange["ecology"][key].reverse()
    other = population.history(initial, [exchange])
    assert (
        reciprocal["checkpoint"] == other["checkpoint"] and reciprocal["frames"] == other["frames"]
    )

    # Merge both surviving sequences. A pending delivery to a retired source is cancelled.
    merger = {
        "phase": {"actions": [{"agent": "c", "send": [{"to": "a", "delay": 2, "value": 1}]}]},
        "ecology": {"mergers": [["a", "d"]], "eligible": []},
    }
    joined = population.resume(history, history["history_sha256"], [merger])
    assert joined == population.history(initial, [step, merger])
    merged = digest(["agents.merge.v1", 2, ["a", "d"]])
    final = joined["checkpoint"]["state"]
    assert agents.roster(final["agents"])[merged]["genome"]["data"] == "ADADD"
    assert not final["queue"] and len(joined["frames"][1]["ecology"]["cancelled"]) == 1
    assert joined["summary"]["individuals"]["d"]["living_descendants"] == 0
    assert joined["summary"]["individuals"]["d"]["additional_fusion_successors"] == 1
    audit = ecology.audit(joined)
    assert (
        audit["closing"] == 8 and audit["totals"]["mergers"] == 1 and audit["totals"]["deaths"] == 1
    )
    assert audit["timeline"][1]["turnover"] == "0"
    more = {
        "phase": {
            "actions": [{"agent": merged, "death": "pool"}, {"agent": immigrant, "birth": 1}]
        },
        "ecology": {"eligible": [immigrant]},
    }
    continued = population.history(initial, [step, merger, more])
    assert continued["summary"]["individuals"]["d"]["extinct"] == 3
    assert ecology.audit(continued)["timeline"][2]["turnover"] == "1/6"

    for changes in (
        {"eligible": ["a"]},
        {"arrivals": spec["arrivals"] * 2},
        {"transfers": spec["transfers"] * 2},
        {"mergers": [["b", "c"], ["c", "d"]]},
        {"mergers": [["a", "b"]]},
        {"transfers": [dict(spec["transfers"][0], donor="e")]},
        {"transfers": [dict(spec["transfers"][0], recipient=immigrant)]},
    ):
        reject(population.history, initial, [dict(step, ecology=dict(spec, **changes))])
    assert doc == json.loads(source.read_text())
    rational = deepcopy(initial)
    rational.update(resource="rational", capacity="10", stocks={"pool": "0"})
    for a in rational["agents"]:
        a["store"] = "1/2"
    arrival = deepcopy(spec["arrivals"][0])
    arrival["agent"]["store"] = "1/3"
    test = population.history(
        rational, [{"phase": {"actions": []}, "ecology": {"arrivals": [arrival]}}]
    )
    assert test["frames"][0]["ecology"]["inventory"]["closing"] == "17/6"
    assert ecology.audit(test)["reproduction"]["per_opportunity"] is None
    legacy = invoke("population", share / "examples/population.json")
    panel = ecology.audit(legacy)
    assert panel["totals"]["birth_transfers"] == 1 and panel["totals"]["rejected"] == 1
    assert panel["reproduction"]["unmeasured_ticks"] == [1, 2]
    recipe = json.loads((share / "examples/selection.json").read_text())
    selected = population.history(
        recipe["initial"],
        [{"phase": recipe["phase"], "selection": recipe["policy"], "arm": "explicit"}],
    )
    assert ecology.audit(selected)["reproduction"] == {
        "eligible": 4,
        "births": 2,
        "per_opportunity": "1/2",
        "unmeasured_ticks": [],
    }
