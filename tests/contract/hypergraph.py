"""Independent serial oracle and canonical H1/H2 checkpoint checks."""
import copy
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

CLI, WORKER, BACKEND, RECEIPT = sys.argv[1:]
ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "tests/fixtures/expected.json").read_text())["graph"]


def call(*args, code=0):
    p = subprocess.run([CLI, *map(str, args)], capture_output=True, text=True, timeout=45)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    return p.stdout


def recipe(name):
    doc = json.loads(call("plan", ROOT / f"examples/{name}.yaml"))["recipe"]
    doc["execution"]["backend"] = BACKEND
    return doc


def trace(root):
    return json.loads((root / "reports/summary.json").read_text())["hypergraph"][0]


def run(name, doc, code=0):
    source = tmp / (name + ".yaml")
    source.write_text(json.dumps(doc))
    dest = tmp / name
    call("run", source, dest, code=code)
    log = trace(dest)
    assert log["backend"] == BACKEND
    return log, dest / log["path"] / "output"


def oracle(edges):
    candidates = sorted([i, j] for i, (a, b, c) in edges.items()
                        for j, (x, d, e) in edges.items()
                        if c == x and b < d and len({a, b, c, d, e}) == 5)
    used, wins, losses = set(), [], []
    result = copy.deepcopy(edges)
    for i, j in candidates:
        if used.intersection((i, j)):
            losses.append([i, j])
        else:
            used.update((i, j))
            wins.append([i, j])
            result[i][1], result[j][1] = edges[j][1], edges[i][1]
    return result, candidates, wins, losses


def snapshot(edges, batch, rewrites, growth=False):
    header = struct.pack("<8sIIIII", b"BSHGRF01", growth, batch, max(edges, default=-1)+1,
                         rewrites, len(edges))
    return header + b"".join(struct.pack("<4I", i, *edges[i]) for i in sorted(edges))


def check(name, edges, horizon=1):
    doc = recipe("hypergraph")
    doc["execution"]["stop"]["at"] = horizon
    doc["model"]["initial"]["edges"] = [dict(id=i, nodes=v) for i, v in edges.items()]
    log, out = run(name, doc)
    rewrites = 0
    for step in range(horizon+1):
        assert (out / f"{step}.hg").read_bytes() == snapshot(edges, step, rewrites)
        if step == horizon:
            assert log["stop_reason"] == "horizon"
            break
        edges, pairs, wins, losses = oracle(edges)
        if edges:
            detail = json.loads((out / f"{step}.matches.json").read_text())
            assert (detail["candidates"], detail["accepted"], detail["rejected"]) == (pairs, wins, losses)
            if name == "chain" and BACKEND != "cpu":
                assert detail["rounds"] == 2
        if not wins:
            assert log["stop_reason"] == "quiescence"
            break
        rewrites += len(wins)
    assert log["total_rewrites"] == rewrites and log["end"] == step
    if edges:
        assert log["placement"]["dispatches"] > 0
    return log


def cross_restore(source, destination, binary, expected):
    # Exercise the worker interchange format without changing campaign placement.
    folder = tmp / ("import-" + destination)
    folder.mkdir()
    output = folder / "output"
    output.mkdir()
    data = (source / "1.hg").read_bytes()
    (folder / "restore.hg").write_bytes(data)
    job = json.loads((source.parent / "input.json").read_text())
    # The new job is bound to the destination campaign's device and receipt.
    target = json.loads((expected.parent / "input.json").read_text())
    job["device"] = target["device"]
    job["placement_sha256"] = target["placement_sha256"]
    job.update(backend=destination, binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
               restore=dict(tick=1, sha256=hashlib.sha256(data).hexdigest()))
    request = folder / "input.json"
    request.write_text(json.dumps(job))
    subprocess.run([binary, request, output], check=True, timeout=45)
    imported = json.loads((output / "evidence.json").read_text())
    assert imported["backend"] == destination and imported["start"] == 1
    assert imported["stop_reason"] == "quiescence" and imported["end"] == 2
    for batch in ("1.hg", "2.hg"):
        assert (output / batch).read_bytes() == (expected / batch).read_bytes()


with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    initial = {int(i): v for i, v in FIXTURE["input"].items()}
    expected, pairs, wins, losses = oracle(initial)
    assert {str(i): v for i, v in expected.items()} == FIXTURE["output"]
    assert wins == FIXTURE["accepted"] and losses == [[10, 30]]
    h1 = check("frozen", initial)
    assert check("permuted", dict(reversed(initial.items())))["sha256"] == h1["sha256"]
    multi = check("multi", initial, 6)
    assert multi["end"] == 2 and multi["attempted_batches"] == 3
    call("restore", tmp / "multi", 1, tmp / "replay")
    assert trace(tmp / "replay")["sha256"]["2"] == multi["sha256"]["2"]
    imports = []
    if BACKEND != "cpu":
        cpu = recipe("hypergraph")
        cpu["execution"]["backend"] = "cpu"
        cpu["execution"]["stop"]["at"] = 6
        source = tmp / "cpu.yaml"
        source.write_text(json.dumps(cpu))
        call("run", source, tmp / "cpu")
        host = tmp / "cpu" / trace(tmp / "cpu")["path"] / "output"
        device = tmp / "multi" / multi["path"] / "output"
        cross_restore(host, BACKEND, Path(WORKER), device)
        cross_restore(device, "cpu", Path(WORKER).with_name("biosphere-hypergraph"), host)
        imports = [["cpu", BACKEND], [BACKEND, "cpu"]]
    chain = check("chain", {i+1: [2*i, 2*i+1, 2*i+2] for i in range(4)})
    assert chain["accepted"] == 2
    check("duplicates", {**initial, 11: initial[10], 21: initial[20]})
    check("hub", {0: [0, 1, 2], **{i: [2, i+2, i+200] for i in range(1, 128)}})
    check("shared", {8: [0, 1, 2], 3: [2, 3, 4], 7: [0, 5, 6], 2: [6, 7, 8]})
    quiet = check("none", {5: [0, 1, 2], 6: [2, 1, 3], 7: [2, 3, 0], 8: [2, 0, 4]}, 128)
    assert quiet["attempted_batches"] == 1 and quiet["checkpoints"] == [0]
    assert quiet["accepted"] == quiet["candidates"] == quiet["committed_batches"] == 0
    call("restore", tmp / "none", 0, tmp / "still")
    restored = trace(tmp / "still")
    assert restored["stop_reason"] == "quiescence" and restored["attempted_batches"] == 1
    assert restored["sha256"] == quiet["sha256"]
    check("empty", {})
    for bad in ([dict(id=1, nodes=[0, 1])], [dict(id=1, nodes=[0, 1, 2])]*2,
                [dict(id=2**32-1, nodes=[0, 1, 2])]):
        doc = recipe("hypergraph")
        doc["model"]["initial"]["edges"] = bad
        invalid = tmp / "invalid.yaml"
        invalid.write_text(json.dumps(doc))
        call("validate", invalid, code=2)

    growth = recipe("growth")
    parent = tmp / "parent"
    capped, out = run("parent", growth, 1)
    assert capped["live_counts"] == [1, 2, 4, 8, 16] and capped["stop_reason"] == "edge_capacity"
    assert capped["attempted_batches"] == 5 and not (out / "5.hg").exists()
    call("reindex", parent, code=1)
    summary = json.loads((parent / "reports/summary.json").read_text())
    assert summary["stopped"] == 1 and not summary["attempts"][0]["selected"]
    call("restore", parent, 4, tmp / "invalid", "--edge-cap", 20, code=2)
    call("restore", parent, 4, tmp / "child", "--edge-cap", 40)
    child = trace(tmp / "child")
    assert child["live_counts"] == [16, 32] and trace(parent) == capped
    growth["model"]["parameters"]["edge_cap"] = 40
    fresh, full = run("fresh", growth)
    assert fresh["sha256"]["5"] == child["sha256"]["5"]
    # The host must publish the same event identities on each forced backend.
    continued = tmp / "child" / child["path"] / "output"
    assert json.loads((full / "1.manifest.json").read_bytes())["birth_ids"] == [
        "c93179f4af648cb54b05be65bf8c1c70", "45eb29225fa4e6cfc13d9138a611570b"]
    for t in range(6):
        n = 2**t
        marker = f"{t}.manifest.json"
        births = json.loads((full / marker).read_bytes())["birth_ids"]
        assert len(set(births)) == n
        if t <= 4:
            assert json.loads((out / marker).read_bytes())["birth_ids"] == births
        if t >= 4:
            assert json.loads((continued / marker).read_bytes())["birth_ids"] == births
        assert (full / f"{t}.hg").read_bytes() == snapshot(
            {i: [0, 1, 2] for i in range(n, 2*n)}, t, n-1, True)
    growth["model"]["initial"]["edges"][0]["id"] = 2**32-3
    overflow, _ = run("overflow", growth, 1)
    assert overflow["stop_reason"] == "id_exhaustion" and overflow["end"] == 0
    (out / "4.hg").write_bytes(b"corrupt")
    call("restore", parent, 4, tmp / "broken", code=2)
    call("reindex", parent, code=2)
    (tmp / "frozen" / h1["path"] / "output/0.matches.json").write_text("{}")
    call("report", tmp / "frozen", code=2)

    receipt = dict(backend=BACKEND, worker_imports=imports, worker_sha256=hashlib.sha256(Path(WORKER).read_bytes()).hexdigest(),
                   placement=h1["placement"], h1=h1["sha256"], accepted=wins, rejected=losses,
                   chain_rounds=chain["decisions"][0]["rounds"], growth=capped["live_counts"], growth_placement=capped["placement"],
                   restored_sha256=child["sha256"]["5"])
    Path(RECEIPT).write_text(json.dumps(receipt, indent=2, sort_keys=True)+"\n")
