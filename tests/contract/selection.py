"""Installed EVO03 comparison, independent eligibility, rank and uniform controls."""

import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(*args):
    return json.loads(subprocess.check_output([cli, "project", "selection", *args], timeout=15))


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import agents, selection

    cli = tmp / "bin/biosphere"
    source = share / "examples/selection.json"
    doc = json.loads(source.read_text())
    state = agents.initial(doc["initial"])
    phase = doc["phase"]
    policy = doc["policy"]
    report = invoke(source)
    selection.verify(state, phase, policy, report)
    arms = report["arms"]
    assert (report["opening"], report["eligible"], report["slots"]) == (4, 4, 2)
    assert report["rank"] == list("bdac")
    assert [r["settled"] for r in report["candidates"].values()] == [4, 3, 4, 3]
    assert arms["ecological"]["selected"] == list("ac")
    assert arms["explicit"]["selected"] == list("bd")
    assert arms["null"]["selected"] == list("ad")
    order = list("abcd")
    for draw in report["lottery"]["draws"]:
        i, j = draw["bound"] - 1, draw["index"]
        order[i], order[j] = order[j], order[i]
    assert order == report["lottery"]["order"]
    for label, arm in arms.items():
        assert arm["receipt"]["before"] == arms["null"]["receipt"]["before"]
        assert arm["receipt"]["inventory"] == "14" and arm["receipt"]["residual"] == "0"
        assert arm["attempts"] == arm["viable"] == 2 and arm["rejected"] == 0
        assert (
            sum(Fraction(r["outcomes"][label]["inclusion"]) for r in report["candidates"].values())
            == 2
        )
    # Paired birth draws and effects agree whenever two arms choose the same parent.
    for i, label in enumerate(("ecological", "explicit")):
        assert arms[label]["receipt"]["conceptions"][i] == arms["null"]["receipt"]["conceptions"][i]

    # All 24 buffer orders. Ties use a shared permutation independent of scores.
    for actions in permutations(phase["actions"]):
        assert selection.compare(state, {"actions": list(actions)}, policy) == report
    tied = selection.compare(state, phase, dict(policy, scores=dict.fromkeys("abcd", 0)))
    assert tied["arms"]["null"] == arms["null"]
    assert tied["arms"]["ecological"] == arms["ecological"]
    assert tied["arms"]["explicit"]["checkpoint"] == arms["null"]["checkpoint"]
    assert all(
        row["outcomes"]["explicit"]["inclusion"] == "1/2" for row in tied["candidates"].values()
    )
    # Enumerate all tie permutations for each score pattern, independently of the runtime.
    for values in product(range(3), repeat=4):
        scores = dict(zip("abcd", values, strict=True))
        test = selection.compare(state, phase, dict(policy, scores=scores))
        possible = Counter()
        for perm in permutations("abcd"):
            possible.update(sorted(perm, key=scores.get, reverse=True)[:2])
        assert (
            test["arms"]["ecological"] == arms["ecological"]
            and test["arms"]["null"] == arms["null"]
        )
        for k, row in test["candidates"].items():
            assert Fraction(row["outcomes"]["explicit"]["inclusion"]) == Fraction(possible[k], 24)
    counts = Counter(
        tuple(sorted(selection.lottery("abcd", seed, 2)[0][:2])) for seed in range(4096)
    )
    assert (
        len(counts) == 6 and sum((n - 4096 / 6) ** 2 / (4096 / 6) for n in counts.values()) < 25
    ), counts
    print("uniform pairs", counts)

    # Unfunded, dead and unselected candidates remain visible. Never replace a failed attempt.
    sparse = deepcopy(state)
    sparse["agents"][1]["store"] = 0
    sparse_phase = deepcopy(phase)
    sparse_phase["actions"][3]["death"] = "pool"
    test = selection.compare(sparse, sparse_phase, policy)
    assert test["eligible"] == 2 and test["opening"] == 4
    assert test["candidates"]["d"]["eligibility"] == "dead"
    assert test["candidates"]["b"]["eligibility"] == "unfunded"
    for reserve, n in ((0, 4), (7, 0)):
        test = selection.compare(state, phase, dict(policy, reserve=reserve))
        assert all(a["attempts"] == n for a in test["arms"].values())
    deletion = {
        "seed": 8,
        "edits": [{"op": "delete", "id": "trim", "chance": [1, 1], "at": 0, "length": 1}],
    }
    failed = selection.compare(state, phase, dict(policy, variation=deletion))
    explicit = failed["arms"]["explicit"]
    assert explicit["selected"] == list("bd") and explicit["viable"] == explicit["rejected"] == 1
    assert failed["arms"]["ecological"]["viable"] == 2
    assert failed["candidates"]["b"]["outcomes"]["explicit"]["status"] == "rejected"
    assert agents.roster(explicit["checkpoint"]["state"]["agents"])["b"]["store"] == 3
    selection.verify(state, phase, dict(policy, variation=deletion), failed)
    for change in (
        {"scores": {"a": 5}},
        {"grant": 0},
        {"seed": True},
        {"scores": dict(policy["scores"], a=False)},
    ):
        reject(selection.compare, state, phase, dict(policy, **change))
    reject(selection.compare, state, {"actions": [{"agent": "a", "birth": 1}]}, policy)
    for field in ("candidates", "arms", "lottery"):
        bad = deepcopy(report)
        bad[field].clear()
        reject(selection.verify, state, phase, policy, bad)
    assert state == agents.initial(doc["initial"])

    # Start a second comparison from a saved arm across a process boundary.
    saved = tmp / "arm.json"
    saved.write_text(json.dumps(arms["explicit"]))
    previous = agents.restore(arms["explicit"]["checkpoint"])
    continuation = {
        "phase": {"actions": []},
        "policy": dict(policy, scores={a["id"]: 0 for a in previous["agents"]}),
    }
    step = tmp / "step.json"
    step.write_text(json.dumps(continuation))
    resumed = invoke(step, saved)
    assert resumed["tick"] == 4 and resumed["opening"] == 6
    selection.verify(previous, continuation["phase"], continuation["policy"], resumed)

    cutoff = selection.compare(state, phase, dict(policy, grant=6))
    assert cutoff["eligible"] == cutoff["slots"] == 0
    assert not cutoff["lottery"]["draws"]
    assert all(a["viable"] == 0 for a in cutoff["arms"].values())
    extinct = {"actions": [{"agent": k, "death": "pool"} for k in "abcd"]}
    empty = selection.compare(state, extinct, policy)
    assert empty["opening"] == 4 and empty["eligible"] == 0
    assert all(r["eligibility"] == "dead" for r in empty["candidates"].values())
    selection.verify(state, extinct, policy, empty)

    # Earlier agents may consume the pool before later ones. The same world
    # must still seed every arm, including the same pending message queue.
    serial = dict(state, activation="asynchronous")
    sequential = deepcopy(phase)
    sequential["order"] = list("dcba")
    sequential["actions"][0]["send"] = [{"to": "d", "value": 4, "delay": 1}]
    serial_report = selection.compare(serial, sequential, policy)
    assert serial_report["arms"]["ecological"]["selected"] == list("cd")
    assert all(a["receipt"]["inbox"]["d"][0]["value"] == 4 for a in serial_report["arms"].values())
    selection.verify(serial, sequential, policy, serial_report)

    exact = deepcopy(state)
    exact.update(resource="rational", capacity="8", stocks={"pool": "5"})
    for a in exact["agents"]:
        a["store"] = "2"
    requests = deepcopy(phase)
    for action in requests["actions"]:
        request = action["requests"][0]
        request["amount"] = str(request["amount"])
    fraction = dict(policy, grant="2", reserve="5/3")
    precise = selection.compare(exact, requests, fraction)
    assert precise["arms"]["ecological"]["selected"] == list("ac")
    assert precise["candidates"]["a"]["settled"] == "11/3"
    assert precise["candidates"]["b"]["settled"] == "17/6"
    selection.verify(exact, requests, fraction, precise)
