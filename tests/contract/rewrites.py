"""RUL04 installed relational compiler, independent serial oracle and atomic reservations."""

import copy
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0, error=None):
    p = subprocess.run([cli, *args], capture_output=True, check=False, timeout=15)
    assert p.returncode == (2 if error else code), (args, p.stderr, p.stdout[:300])
    if error:
        assert not p.stdout and error in p.stderr.decode(), p.stderr
        return None
    return json.loads(p.stdout)


def write(name, data):
    path = tmp / name
    path.write_text(json.dumps(data))
    return path


def compile_rule(rule, error=None):
    return call("sdk", "compile", write("rule.json", rule), error=error)


def run(program, edges=None, previous=None, code=0, error=None, backend="cpu", **options):
    world = {
        "schema": "ordered-world.v1",
        "mode": "snapshot",
        "steps": 1,
        "edge_cap": 128,
        "node_cap": 128,
        **options,
    }
    if edges is not None:
        world["edges"] = [{"id": i, "pins": list(v)} for i, v in edges.items()]
    args = [write("previous.json", previous)] if previous else []
    return call(
        "sdk",
        "execute",
        write("program.json", program),
        write("world.json", world),
        backend,
        *args,
        code=code,
        error=error,
    )


def graph(result):
    return {e["id"]: e["pins"] for e in result["checkpoint"]["state"]["edges"]}


def accepted(result, step=0):
    return [p for p in result["trace"][step]["proposals"] if p["decision"] == "accepted"]


def oracle(edges, reverse=False):
    pairs = sorted(
        (
            (i, j)
            for i, (a, b, c) in edges.items()
            for j, (x, d, e) in edges.items()
            if i != j and c == x and len({a, b, c, d, e}) == 5 and b < d
        ),
        key=lambda p: p[::-1] if reverse else p,
    )
    out = copy.deepcopy(edges)
    owners = {}
    expected = []
    for k, (i, j) in enumerate(pairs):
        blocker = min((owners[u] for u in (i, j) if u in owners), default=None)
        expected.append((i, j, blocker))
        if blocker is None:
            owners[i] = owners[j] = k
            out[i][1], out[j][1] = edges[j][1], edges[i][1]
    return out, expected


def h1():
    sample = call(
        "sdk", "execute", write("swap.json", swap), examples / "ordered-world.yaml", "cpu"
    )
    assert [p["order"] for p in accepted(sample)] == [[10, 20], [40, 50]]
    assert graph(sample) == {
        10: [0, 3, 2],
        20: [2, 1, 4],
        30: [2, 5, 6],
        40: [7, 10, 9],
        50: [9, 8, 11],
    }
    assert sample["trace"][0]["proposals"][1]["blocked_by"] == 0
    more = run(swap, previous=sample, steps=2)
    assert more["status"] == "quiescence" and more["checkpoint"]["state"]["accepted"] == 3
    assert more["initial_sha256"] == sample["checkpoint"]["sha256"]
    chain = {i + 1: [2 * i, 2 * i + 1, 2 * i + 2] for i in range(4)}
    result = run(swap, chain)
    assert [p["order"] for p in accepted(result)] == [[1, 2], [3, 4]]
    assert [r["decision"] for r in result["trace"][0]["proposals"]] == [
        "accepted",
        "conflict",
        "accepted",
    ]
    permuted = run(swap, dict(reversed(chain.items())))
    assert result["trace"] == permuted["trace"] and result["checkpoint"] == permuted["checkpoint"]
    serial = run(swap, chain, mode="serial", steps=2)
    assert (
        len(accepted(serial)) == 1 and serial["trace"][0]["proposals"][1]["decision"] == "rematch"
    )
    # After (1,2) changes edge 2, the rematched (2,3) reads its new middle pin.
    assert (
        accepted(serial, 1)[0]["order"] == [2, 3] and accepted(serial, 1)[0]["bindings"]["b"] == 1
    )
    assert graph(serial) != graph(result)
    reverse = compile_rule(dict(base, order=["y", "x"]))
    rng = random.Random(438)
    for trial in range(20):
        edges = {k: [rng.randrange(9) for _ in range(3)] for k in rng.sample(range(100), 15)}
        expected, proposals = oracle(edges, trial % 2)
        observed = run(reverse if trial % 2 else swap, edges)
        assert graph(observed) == expected
        assert [
            (p["edges"]["x"], p["edges"]["y"], p.get("blocked_by"))
            for p in observed["trace"][0]["proposals"]
        ] == proposals


def growth():
    first = {1: [0, 1, 2]}
    # Express the original H2 rule without the dedicated double_live kernel.
    copying = copy.deepcopy(split["program"]["rules"]["split.edge"])
    copying.update(id="copy", fresh=[], limits={"emits": 2, "fresh_nodes": 0})
    for item in copying["replace"]:
        item["pins"] = ["a", "b", "c"]
    doubled = run(compile_rule(copying), first, steps=5, edge_cap=20, code=1)
    assert graph(doubled) == {i: [0, 1, 2] for i in range(16, 32)}
    assert doubled["checkpoint"]["state"]["next_edge"] == 32
    stopped = run(split, first, steps=5, edge_cap=20, code=1)
    assert stopped["status"] == "edge_capacity"
    assert stopped["checkpoint"] == run(split, first, steps=4)["checkpoint"]
    assert len(graph(stopped)) == 16 and stopped["checkpoint"]["state"]["batch"] == 4
    assert all(
        r["decision"] == "uncommitted" and "emitted" not in r and "fresh" not in r
        for r in stopped["trace"][-1]["proposals"]
    )
    resumed = run(split, previous=stopped, edge_cap=32)
    whole = run(split, first, steps=5)
    assert resumed["checkpoint"] == whole["checkpoint"] and resumed["trace"] == whole["trace"][-1:]
    assert set(graph(whole)) == set(range(32, 64))
    for key in ("node_births", "edge_births"):
        pairs = whole["checkpoint"]["state"][key]
        assert len({v for _, v in pairs}) == len(pairs)
    # Capacity fits the first winner only. Nothing in the batch may leak.
    for edges, caps, reason in [
        ({1: [0, 1, 2], 4: [2, 3, 4]}, {"node_cap": 6}, "node_capacity"),
        ({1: [0, 1, 2], 4: [2, 3, 4]}, {"edge_cap": 3}, "edge_capacity"),
        ({4294967293: [0, 1, 2]}, {}, "id_exhaustion"),
        ({1: [0, 1, 4294967294]}, {}, "id_exhaustion"),
    ]:
        failed = run(split, edges, code=1, **caps)
        assert failed["status"] == reason and graph(failed) == edges
        assert failed["checkpoint"]["sha256"] == failed["initial_sha256"]
    # Removing an unrelated earlier birth shifts allocator handles only.
    all_edges = run(split, {1: [1, 2, 3], 4: [5, 6, 7]})
    alone = run(split, {4: [5, 6, 7]})
    a, b = accepted(all_edges)[1], accepted(alone)[0]
    assert a["event"] == b["event"] and a["fresh"]["middle"]["id"] != b["fresh"]["middle"]["id"]
    assert a["fresh"]["middle"]["birth"] == b["fresh"]["middle"]["birth"]
    assert [x["birth"] for x in a["emitted"]] == [x["birth"] for x in b["emitted"]]
    assert graph(alone) == {5: [5, 6, 8], 6: [8, 6, 7]}
    for result in [alone, all_edges]:
        for row in accepted(result):
            for item in row["emitted"]:
                expected = json.dumps(
                    ["rewrite.edge.v1", row["event"], item["edge"]], separators=(",", ":")
                )
                assert item["birth"] == hashlib.sha256(expected.encode()).hexdigest()[:32]
    damaged = copy.deepcopy(stopped)
    damaged["checkpoint"]["state"]["next_edge"] += 1
    run(split, previous=damaged, error="checkpoint mismatch")
    run(swap, previous=stopped, error="checkpoint mismatch")
    run(split, previous=stopped, mode="serial", error="checkpoint mismatch")


def competition():
    short = dict(
        base,
        id="short",
        match=[{"edge": "x", "pins": ["a", "a", "b"]}],
        order=["x"],
        guard={},
        replace=[{"preserve": "x", "pins": ["b", "a"]}],
    )
    alternate = dict(short, id="alternative", replace=[])

    def rules(*items):
        return compile_rule({"schema": "rewrite-rules.v1", "rules": items})

    data = {1: [3, 3, 3], 2: [3, 3, 3], 3: [3, 1, 3]}
    ties = rules(short, alternate)
    assert ties["semantic_sha256"] == rules(alternate, short)["semantic_sha256"]
    assert graph(run(ties, data)) == {3: [3, 1, 3]}
    high = rules(dict(short, priority=4), alternate)
    assert graph(run(high, data)) == {1: [3, 3], 2: [3, 3], 3: [3, 1, 3]}
    # One context edge can support two read-only users. Deletion conflicts in either order.
    context = dict(
        short,
        id="reader",
        match=[{"edge": "x", "pins": ["a", "b"]}, {"edge": "y", "pins": ["a"], "read_only": True}],
        order=["y", "x"],
        replace=[{"preserve": "x", "pins": ["b", "a"]}],
    )
    delete = dict(short, id="remove", match=[{"edge": "x", "pins": ["a"]}], replace=[])
    graph_in = {1: [0], 2: [0, 2], 3: [0, 3]}
    observed = run(rules(context, delete), graph_in)
    assert graph(observed) == {1: [0], 2: [2, 0], 3: [3, 0]}
    assert observed["trace"][0]["proposals"][-1]["blocked_by"] == 0
    assert graph(run(rules(context, dict(delete, priority=1)), graph_in)) == {2: [0, 2], 3: [0, 3]}
    # Two equal triples are separate edge identities. A candidate cannot bind itself twice.
    pair = dict(base, guard={}, replace=[{"create": "joined", "pins": ["a", "b", "e"]}])
    prog = compile_rule(pair)
    assert run(prog, {1: [1, 1, 1]})["status"] == "quiescence"
    merged = run(prog, {1: [1, 1, 1], 2: [1, 1, 1], 3: [2, 2, 2], 4: [2, 2, 2]})
    assert merged["candidates"] == 4 and graph(merged) == {5: [1, 1, 1], 6: [2, 2, 2]}
    assert merged["checkpoint"]["state"]["next_edge"] == 7
    run(prog, {i: [1, 1, 1] for i in range(66)}, error="candidate budget")
    # Large join with no matching guard still has a work bound.
    unselective = dict(
        base,
        match=[{"edge": "x", "pins": ["a"]}, {"edge": "y", "pins": ["b"]}],
        guard={"less_than": ["a", "b"]},
        replace=[],
    )
    run(
        compile_rule(unselective),
        {i: [1] for i in range(1001)},
        edge_cap=1024,
        error="visit budget",
    )


def invalid():
    for edits, reason in [
        ({"replace": [{"preserve": "x", "pins": ["missing"]}]}, "unbound output"),
        ({"replace": [base["replace"][0]] * 2}, "duplicate output"),
        ({"match": [base["match"][0]] * 2}, "duplicate edge"),
        ({"guard": {"less_than": ["a", "other"]}}, "unbound guard"),
        (
            {"match": [dict(base["match"][0], read_only=True), base["match"][1]]},
            "undeclared writer",
        ),
        ({"order": ["x", "x"]}, "edge order"),
        ({"priority": -1}, "integer"),
        ({"conflict": "race"}, "unsupported"),
        ({"limits": {"emits": 1, "fresh_nodes": 0}}, "emit limit"),
        ({"fresh": ["n"]}, "list length"),
        ({"limits": {"emits": 2, "fresh_nodes": 1}, "fresh": ["c"]}, "duplicate node"),
    ]:
        compile_rule(dict(base, **edits), error=reason)
    compile_rule({"schema": "rewrite-rules.v1", "rules": [base, base]}, error="duplicate rule ID")
    changed = copy.deepcopy(swap)
    changed["program"]["rules"]["swap.middle"]["priority"] = 1
    run(changed, {}, error="changed program")
    run(swap, {}, backend="metal", error="requires cpu")
    # The new SDK profile must never execute under a binary lattice history.
    output = tmp / "wrong.json"
    call(
        "project",
        "laws",
        "start",
        examples / "swap-middle.yaml",
        examples / "ordered-world.yaml",
        output,
        error="Expected a local lattice expression",
    )
    assert not output.exists()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    swap = call("sdk", "compile", examples / "swap-middle.yaml")
    split = call("sdk", "compile", examples / "split-edge.yaml")
    base = swap["program"]["rules"]["swap.middle"]
    assert compile_rule(base)["semantic_sha256"] == swap["semantic_sha256"]
    h1()
    growth()
    competition()
    invalid()
