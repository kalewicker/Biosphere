"""Installed EVO01 encoding, funded reproduction, variation and replay checks."""

import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(*args):
    return json.loads(subprocess.check_output([cli, "project", "agents", *args], timeout=15))


def variant(g, op, **fields):
    edit = dict(id="test", op=op, chance=[1, 1], **fields)
    policy = {"seed": 1, "edits": [edit]}
    copy, log = vary(g, policy, actors, child, 1)
    assert replay(g, policy, actors, child, 1, log) == copy
    return copy


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled.agents import advance, initial, restore, roster
    from engines.coupled.genomes import decode, replay, vary
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    source = share / "examples/genomes.json"
    doc = json.loads(source.read_text())
    state = initial(doc["initial"])
    actors = roster(state["agents"])
    phase = doc["phase"]
    result = invoke(source)
    receipt = result["receipt"]
    next_state = restore(result["checkpoint"])
    assert (next_state, receipt) == advance(state, phase)
    reordered = deepcopy(state)
    reordered["agents"].reverse()
    assert advance(reordered, {"actions": phase["actions"][::-1]}) == (next_state, receipt)
    child = digest(["agents.birth.v1", "first", 1])
    offspring = roster(next_state["agents"])
    assert offspring[child]["genome"] == {"kind": "sequence", "data": "AxCD"}
    sequence = actors["first"]["genome"]
    grammar = actors["second"]["genome"]
    policy = phase["actions"][0]["variation"]
    log = receipt["conceptions"][0]["variation"]
    assert replay(sequence, policy, actors, child, 1, log) == offspring[child]["genome"]
    for field in ("draws", "edits"):
        bad = deepcopy(log)
        bad["records"][1][field].clear()
        reject(replay, sequence, policy, actors, child, 1, bad)
    assert offspring[receipt["births"][1]["child"]]["genome"] == grammar
    assert [decode(dict(grammar, steps=i))["phenotype"] for i in range(4)] == [
        "A",
        "AB",
        "ABA",
        "ABAAB",
    ]
    assert decode(grammar)["cost"] == 11
    reject(decode, dict(grammar, steps=16))
    assert variant(grammar, "rule", symbol="B", value="B")["rules"]["B"] == "B"
    assert grammar["rules"]["B"] == "A"
    graph = {"kind": "graph", "data": "AB", "edges": [[0, 1, "signal"]]}
    decoded = decode(graph)
    decoded["phenotype"]["edges"].clear()
    assert graph["edges"] == [[0, 1, "signal"]]
    assert variant(graph, "edge", edge=[0, 1, "signal"])["edges"] == []
    reject(decode, dict(graph, edges=[[0, 2, "signal"]]))
    program = {"kind": "program", "data": "ABDR"}
    assert decode(program)["phenotype"] == "BABA"
    reject(decode, dict(program, data="ADDDDDDDD"))
    direct = dict(sequence, kind="direct")
    for g in (direct, sequence, grammar, program, graph):
        clone, trace = vary(g, {"seed": 5, "edits": []}, actors, child, 1)
        assert clone == g and clone is not g and not trace["changed"]
        assert trace["source"] == trace["result"]
    reject(variant, direct, "insert", at=0, value="A")
    assert variant(sequence, "duplicate", at=1, length=2)["data"] == "ABCBCD"
    assert variant(sequence, "invert", at=0, length=3)["data"] == "CBAD"
    actors["donor"] = {"genome": dict(sequence, data="wxyz")}
    assert variant(sequence, "transfer", at=2, donor="donor", start=1, length=2)["data"] == "ABxyCD"
    assert sequence["data"] == "ABCD"
    # A rejected proposal leaves its grant available, even when the parent dies.
    failed = deepcopy(phase)
    failed["actions"][0]["death"] = "pool"
    failed["actions"][0]["variation"]["edits"][1]["length"] = 7
    after, receipt = advance(state, failed)
    assert receipt["rejections"] == {"short edit interval": 1}
    assert after["stocks"]["pool"] == 5 and child not in roster(after["agents"])
    assert len(receipt["births"]) == 1 and receipt["residual"] == "0"
    assert len(receipt["conceptions"][0]["variation"]["records"]) == 2
    assert state == initial(doc["initial"])
    del failed["actions"][0]["death"]
    alive, failed_receipt = advance(state, failed)
    assert roster(alive["agents"])["first"] == actors["first"]
    assert (
        replay(
            sequence,
            failed["actions"][0]["variation"],
            actors,
            child,
            1,
            failed_receipt["conceptions"][0]["variation"],
        )
        is None
    )
    neutral = {"id": "unused", "op": "rule", "symbol": "B", "value": "BA", "chance": [1, 1]}
    altered, trace = vary(dict(grammar, steps=1), {"seed": 5, "edits": [neutral]}, actors, child, 1)
    assert altered["rules"]["B"] == "BA" and trace["source"] != trace["result"]
    assert not trace["changed"]
    # Exceed the growth limit with a valid rule replacement, without retry.
    growth = dict(neutral, symbol="A", value="A" * 12)
    bad, trace = vary(grammar, {"seed": 5, "edits": [growth]}, actors, child, 1)
    assert bad is None and trace["rejected"] == "expansion limit"
    assert len(trace["records"]) == 1 and grammar["rules"]["A"] == "AB"
    # Resume in a new process and compare with an uninterrupted phase.
    saved = tmp / "saved.json"
    saved.write_text(json.dumps(result))
    next_phase = {"actions": [{"agent": child, "birth": 1, "variation": policy}]}
    step = tmp / "next.json"
    step.write_text(json.dumps({"phase": next_phase}))
    resumed = invoke(step, saved)
    assert advance(next_state, next_phase) == (restore(resumed["checkpoint"]), resumed["receipt"])

    # Independent seeds, eight sites, p=1/4. Check counts and dispersion,
    # including the binomial tails pooled into a single 5+ category.
    g = dict(sequence, data="AAAAAAAA")
    edit = {"op": "substitute", "chance": [1, 4], "id": "point"}
    counts = [0] * 6
    for seed in range(4096):
        mutated, trace = vary(g, {"seed": seed, "edits": [edit]}, actors, child, 1)
        n = len(trace["records"][0]["edits"])
        assert n == 8 - mutated["data"].count("A")
        counts[min(n, 5)] += 1
    expected = [4096 * math.comb(8, k) * 0.25**k * 0.75 ** (8 - k) for k in range(5)]
    expected.append(4096 - sum(expected))
    assert sum((x - y) ** 2 / y for x, y in zip(counts, expected, strict=True)) < 25, counts
    print("attempt counts", counts)
    for p in (0, 1):
        mutated, trace = vary(
            g, {"seed": 0, "edits": [dict(edit, chance=[p, 1])]}, actors, child, 1
        )
        assert len(trace["records"][0]["edits"]) == 8 * p
    reject(vary, g, {"seed": 5, "edits": [edit, edit]}, actors, child, 1)
