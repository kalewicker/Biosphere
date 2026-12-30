"""SUB06 installed CPU agent phases, independent integer shares and durable messages."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory


def refuse(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(source, previous=None, fail=False):
    cmd = [cli, "project", "agents", source]
    if previous:
        cmd.append(previous)
    result = subprocess.run(cmd, check=False, capture_output=True, timeout=10)
    assert result.returncode == (2 if fail else 0), result.stderr
    if fail:
        assert not result.stdout
        return None
    return json.loads(result.stdout)


def oracle(total, weights):
    demand = sum(weights)
    if demand <= total:
        return list(weights)
    quotients = [divmod(total * w, demand) for w in weights]
    result = [q for q, _ in quotients]
    order = sorted(range(len(weights)), key=lambda i: (-quotients[i][1], i))
    for i in order[: total - sum(result)]:
        result[i] += 1
    return result


def case(weights, total, activation="synchronous"):
    ids = "abcd"[: len(weights)]
    state = initial(
        {
            "resource": "integer",
            "activation": activation,
            "capacity": 100,
            "stocks": {"water": total},
            "agents": [
                {"id": i, "population": "first" if i < "c" else "second", "store": 0} for i in ids
            ],
        }
    )
    actions = [
        {"agent": i, "requests": [{"id": "ask-" + i, "source": "water", "amount": weight}]}
        for i, weight in zip(ids, weights, strict=True)
    ]
    return state, {"actions": actions}


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    examples = tmp / "share/biosphere/examples"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from engines.coupled.agents import advance, initial, restore, snapshot
    from engines.coupled.ledger import Request, settle_units
    from runtime.plan import digest

    # Each of the 576 storage and submission order pairs must reproduce the entire receipt.
    world, phase = case([7, 3, 7, 2], 11)
    ref, receipt = advance(world, phase)
    assert [a["store"] for a in ref["agents"]] == oracle(11, [7, 3, 7, 2])
    with ThreadPoolExecutor(4) as pool:
        for storage in permutations(world["agents"]):
            for actions in permutations(phase["actions"]):
                assert advance(
                    dict(world, agents=list(storage)), {"actions": list(actions)}, pool
                ) == (ref, receipt)
    for weights in product(range(5), repeat=3):
        claims = [Request(0, i, 0, w) for i, w in enumerate(weights)]
        for stock in range(14):
            left, balances, rows = settle_units([stock], [0] * 3, 5, reversed(claims))
            assert list(balances) == oracle(stock, weights)
            assert left == (max(0, stock - sum(weights)),)
            assert all(type(r.accepted) is int for r in rows)
    huge = 2**60
    assert settle_units(
        [1], [0, 0], huge + 1, [Request(0, 0, 0, huge), Request(0, 1, 0, huge + 1)]
    )[1] == (0, 1)
    refuse(settle_units, [1], [0], 2, [Request(0, 0, 0, Fraction(1, 2))])
    refuse(settle_units, [1], [0], 2, [Request(0, 0, 0, 1)] * 2)

    pair, claims = case([2, 2], 3)
    divisible = dict(
        pair,
        resource="rational",
        capacity="2",
        stocks={"water": "3"},
        agents=[dict(a, store="0") for a in pair["agents"]],
    )
    rational = deepcopy(claims)
    for a in rational["actions"]:
        a["requests"][0]["amount"] = "2"
    split, _ = advance(divisible, rational)
    assert [a["store"] for a in split["agents"]] == ["3/2", "3/2"]
    assert restore(snapshot(split)) == split
    # A second port competes independently against each stock with a shared receiver limit.
    multi = deepcopy(claims)
    multi["actions"][0]["requests"].append({"id": "extra", "source": "ice", "amount": 3})
    sources = dict(pair, stocks={"water": 3, "ice": 2}, capacity=5)
    result, _ = advance(sources, multi)
    reissued = deepcopy(multi)
    reissued["actions"][0]["requests"].reverse()
    assert advance(sources, reissued) == advance(sources, multi)
    empty = initial(
        {
            "activation": "synchronous",
            "resource": "integer",
            "capacity": 0,
            "stocks": {},
            "agents": [],
        }
    )
    assert advance(empty, {"actions": []})[0] == dict(empty, tick=1)
    assert result["stocks"] == {"water": 0, "ice": 0} and result["agents"][0]["store"] == 4
    refuse(advance, dict(sources, capacity=4), multi)
    duplicate = deepcopy(multi)
    duplicate["actions"][0]["requests"][1].update(id="ask-b", signal=255)
    refuse(advance, sources, duplicate)
    refuse(advance, result, multi)
    refuse(advance, pair, dict(claims, order=["a", "b"]))
    asynchronous = dict(pair, activation="asynchronous")
    for a in claims["actions"]:
        a["requests"][0]["minimum_stock"] = 2
    assert [t["accepted"] for t in advance(pair, claims)[1]["transfers"]] == [2, 1]
    for order in (["a", "b"], ["b", "a"]):
        state, row = advance(asynchronous, dict(claims, order=order))
        assert row["order"] == order and row["transfers"][0]["agent"] == order[0]
        assert state["stocks"] == {"water": 1} and row["suppressed"] == ["ask-" + order[1]]
    refuse(advance, asynchronous, dict(claims, order=["a", "a"]))

    first = invoke(examples / "agents.json")
    saved = tmp / "previous.json"
    saved.write_text(json.dumps(first))
    old = restore(first["checkpoint"])
    receipt = first["receipt"]
    assert receipt["order"] == ["a", "b"] and [r["accepted"] for r in receipt["transfers"]] == [
        2,
        1,
    ]
    child = receipt["births"][0]["child"]
    assert (
        child not in receipt["order"] and old["retired"] == ["a"] and old["stocks"]["spring"] == 1
    )
    assert next(a for a in old["agents"] if a["id"] == child)["components"] == {"range": 1}
    assert len(old["queue"]) == 1
    second = invoke(examples / "agents-next.json", saved)
    direct, record = advance(old, json.loads((examples / "agents-next.json").read_text())["phase"])
    assert second == {"checkpoint": snapshot(direct), "receipt": record}
    assert child in record["order"] and record["inbox"]["b"][0]["from"] == "a"
    assert direct["queue"] == [] and record["transfers"][0]["accepted"] == 2
    assert advance(direct, {"actions": []})[1]["inbox"] == {}
    assert record["inventory"] == "5"
    refuse(advance, old, {"actions": [{"agent": "a"}]})
    # The newborn can request from the stock returned at the end of the previous phase.
    funded, _ = advance(
        old,
        {
            "actions": [
                {"agent": child, "requests": [{"id": "new", "source": "spring", "amount": 1}]}
            ]
        },
    )
    assert next(a for a in funded["agents"] if a["id"] == child)["store"] == 2
    assert funded["stocks"]["spring"] == 0
    refuse(advance, pair, {"actions": [{"agent": child}]})
    altered = deepcopy(first)
    altered["checkpoint"]["state"]["queue"].clear()
    saved.write_text(json.dumps(altered))
    invoke(examples / "agents-next.json", saved, fail=True)
    for field, value in (("due", 1), ("to", "a"), ("id", "fake")):
        corrupt = deepcopy(first["checkpoint"])
        corrupt["state"]["queue"][0][field] = value
        corrupt["sha256"] = digest({"state": corrupt["state"], "schema": corrupt["schema"]})
        refuse(restore, corrupt)
    undelivered, _ = advance(
        pair, {"actions": [{"agent": "a", "send": [{"to": "b", "value": 2, "delay": 3}]}]}
    )
    gone, event = advance(undelivered, {"actions": [{"agent": "b", "death": "water"}]})
    assert event["cancelled"] == [undelivered["queue"][0]["id"]] and not gone["queue"]
    before = deepcopy(old)
    refuse(advance, old, {"actions": [{"agent": "b", "birth": 5}]})
    assert old == before

    # Parent and child inherit equal components without sharing a mutable mapping.
    family = deepcopy(pair)
    family["agents"][0]["components"] = {"range": 1}
    grown, birth = advance(family, {"actions": [{"agent": "a", "birth": 0}]})
    members = {row["id"]: row for row in grown["agents"]}
    members[birth["births"][0]["child"]]["components"]["range"] = 2
    assert members["a"]["components"]["range"] == family["agents"][0]["components"]["range"] == 1
    full = deepcopy(pair)
    full["agents"] = [dict(pair["agents"][0], id=f"agent{i:03d}") for i in range(256)]
    original = deepcopy(full)
    refuse(advance, full, {"actions": [{"agent": "agent000", "birth": 0}]})
    assert full == original
