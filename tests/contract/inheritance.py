"""EVO02 installed parent maps, transfer, vertical state and paired environment controls."""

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


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import agents, inheritance
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    source = share / "examples/inheritance.json"
    doc = json.loads(source.read_text())
    state = agents.initial(doc["initial"])
    actors = agents.roster(state["agents"])
    phase = doc["phase"]
    action = phase["actions"][0]
    result = json.loads(subprocess.check_output([cli, "project", "agents", source], timeout=15))
    receipt = result["receipt"]
    attempt = receipt["conceptions"][0]
    updated = agents.replay_inheritance(state, phase, receipt)
    assert updated == agents.restore(result["checkpoint"])
    newborn = inheritance.reconstruct(actors, action, 1, attempt)
    key = digest(["agents.birth.v1", "first", 1])
    assert newborn == {
        "id": key,
        "population": "west",
        "store": 2,
        "genome": {"kind": "sequence", "data": "ABRSxy"},
        "components": {"speed": 3},
        "learned": {"cue": 7},
    }
    assert receipt["births"] == [{"parent": "first", "child": key, "store": 2}]
    info = attempt["inheritance"]
    assert [x["parent"] for x in info["intervals"]] == ["first", "second"]
    assert info["loci"] == [
        ["parent", "first", 0],
        ["parent", "first", 1],
        ["transfer", "patch", 1],
        ["transfer", "patch", 2],
        ["parent", "second", 1],
        ["parent", "second", 2],
    ]
    assert info["transfers"][0]["donor"] == "donor" and updated["retired"] == ["donor"]
    assert receipt["environment"] == {"before": {"pool": 8}, "after": {"pool": 4}}
    assert receipt["inventory"] == "15"
    assert agents.advance(state, {"actions": phase["actions"][::-1]}) == (updated, receipt)
    assert state == agents.initial(doc["initial"])

    for field in ("vertical", "intervals", "loci", "transfers"):
        bad = deepcopy(attempt)
        bad["inheritance"][field].clear()
        reject(inheritance.reconstruct, actors, action, 1, bad)
    bad = deepcopy(receipt)
    bad["environment"]["after"]["pool"] = 8
    reject(agents.replay_inheritance, state, phase, bad)
    reject(agents.common_environment, updated, key, {"other": 4})
    worlds = agents.common_environment(updated, key, state["stocks"])
    assert worlds["resident"]["agents"] == worlds["common"]["agents"] == [newborn]
    request = {
        "actions": [{"agent": key, "requests": [{"id": "feed", "source": "pool", "amount": 7}]}]
    }
    assert [agents.advance(w, request)[0]["agents"][0]["store"] for w in worlds.values()] == [6, 9]
    assert updated["stocks"] == {"pool": 4}

    # Restore in a fresh process. The same two parents may reproduce again.
    checkpoint = tmp / "checkpoint.json"
    checkpoint.write_text(json.dumps(result))
    follow = tmp / "next.json"
    again = {"actions": [{"agent": "first", "birth": 1, "inheritance": action["inheritance"]}]}
    follow.write_text(json.dumps({"phase": again}))
    resumed = json.loads(
        subprocess.check_output([cli, "project", "agents", follow, checkpoint], timeout=15)
    )
    final = agents.replay_inheritance(updated, again, resumed["receipt"])
    assert final == agents.restore(resumed["checkpoint"])
    sibling = digest(["agents.birth.v1", "first", 2])
    assert agents.roster(final["agents"])[sibling]["genome"]["data"] == "ABxy"
    assert sibling != key
    clone, _ = agents.advance(state, {"actions": [{"agent": "first", "birth": 1}]})
    a = agents.roster(clone["agents"])[key]
    assert a["components"] == {"speed": 3} and not a.get("learned") and "transient" not in a
    # Exhaust all nonempty source intervals on a four-letter second parent.
    for prefix in range(1, 5):
        for start in range(4):
            for length in range(1, 5 - start):
                policy = deepcopy(action["inheritance"])
                policy["cross"].update(prefix=prefix, start=start, length=length)
                g, _ = inheritance.founder(actors, "first", policy)
                assert g["data"] == "ABCD"[:prefix] + "wxyz"[start : start + length]
    fixed = deepcopy(actors)
    for actor in fixed.values():
        actor["genome"]["kind"] = "direct"
    aligned = deepcopy(action["inheritance"])
    reject(inheritance.founder, fixed, "first", aligned)
    aligned["cross"]["start"] = 2
    assert inheritance.founder(fixed, "first", aligned)[0]["data"] == "AByz"
    for change in ({"mate": "first"}, {"mate": "missing"}, {"length": 4}, {"prefix": True}):
        invalid = deepcopy(phase)
        invalid["actions"][0]["inheritance"]["cross"].update(change)
        reject(agents.advance, state, invalid)
    for change in (
        {"learned": {"cue": "donor"}},
        {"components": {"missing": "first"}},
        {"transient": {"active": "first"}},
    ):
        invalid = deepcopy(phase)
        invalid["actions"][0]["inheritance"].update(change)
        reject(agents.advance, state, invalid)

    edited = deepcopy(phase)
    edits = edited["actions"][0]["variation"]["edits"]
    for op, props in [
        ("invert", {"at": 1, "length": 4}),
        ("duplicate", {"at": 1, "length": 2}),
        ("delete", {"at": 3, "length": 1}),
        ("insert", {"at": 0, "value": "K"}),
    ]:
        edits.append(dict(id=op, op=op, chance=[1, 1], **props))
    end, log = agents.advance(state, edited)
    assert agents.replay_inheritance(state, edited, log) == end
    assert agents.roster(end["agents"])[key]["genome"]["data"] == "KAxSSRBy"
    edits.append({"id": "point", "op": "substitute", "chance": [1, 1]})
    end, log = agents.advance(state, edited)
    assert agents.replay_inheritance(state, edited, log) == end
    assert all(k == "mutation" for k, _, _ in log["conceptions"][0]["inheritance"]["loci"])

    # Removing vertical transmission must leave the encoded offspring and world unchanged.
    reset = deepcopy(phase)
    reset["actions"][0]["inheritance"]["learned"] = {}
    empty, log = agents.advance(state, reset)
    assert agents.replay_inheritance(state, reset, log) == empty
    assert agents.roster(empty["agents"])[key] == dict(newborn, learned={})
    assert empty["stocks"] == updated["stocks"]
    rejected = deepcopy(phase)
    rejected["actions"][0]["variation"]["edits"][0]["length"] = 4
    failed, log = agents.advance(state, rejected)
    assert agents.replay_inheritance(state, rejected, log) == failed
    assert log["rejections"] == {"short donor interval": 1} and not log["births"]
    assert agents.roster(failed["agents"])["first"]["store"] == 9
    assert failed["stocks"] == updated["stocks"]

    rational = deepcopy(state)
    rational.update(resource="rational", capacity="10", stocks={"pool": "17/2"})
    for agent in rational["agents"]:
        agent["store"] = str(agent["store"])
    exact = deepcopy(phase)
    exact["actions"][0]["birth"] = "3/2"
    exact["actions"][0]["requests"][0]["amount"] = "9/2"
    end, log = agents.advance(rational, exact)
    assert agents.replay_inheritance(rational, exact, log) == end
    assert end["stocks"] == {"pool": "5"}
