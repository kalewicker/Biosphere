"""Compare every VM checkpoint and event across CPU and batched instruction dispatch."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
examples = Path(__file__).resolve().parents[2] / "examples"
cases = []


def invoke(doc, previous=None, *, device=False, reject=False):
    src.write_text(json.dumps(doc))
    args = [cli, "substrate", src]
    if previous is not None:
        prior.write_text(json.dumps(previous))
        args.append(prior)
    if device:
        if backend == "host-test":
            args = [worker, *args[2:]]
        else:
            args.extend(["--backend", backend])
    p = subprocess.run(args, capture_output=True, check=False, timeout=45)
    assert p.returncode == (2 if reject else 0), p.stderr
    if reject:
        assert not p.stdout
        return None
    return json.loads(p.stdout)


def compare(doc, previous=None):
    cpu = invoke(doc, previous)
    result = invoke(doc, previous, device=True)
    place = result.pop("placement")
    assert result == cpu
    count = len(doc.get("instances", [None]))
    assert place["backend"] == backend and place["operation"] == "vm.execute.v1"
    assert place["device"] and place["runtime"] and place["group_width"] > 0
    assert place["dispatches"] == 1 and place["instances"] == count
    assert place["device_buffer_bytes"] == 3368 * count
    cases.append(
        {
            "placement": place,
            "result_sha256": hashlib.sha256(json.dumps(cpu, sort_keys=True).encode()).hexdigest(),
        }
    )
    return {**result, "placement": place}


def lane(name, ops, *, budget=100000, quantum=16, tape=(42,), inbox=()):
    code = [{"op": op, "operand": arg} for op, arg in ops]
    return {
        "kind": "vm",
        "initial": {"id": name, "budget": budget, "tape": list(tape), "code": code},
        "inbox": list(inbox),
        "quantum": quantum,
    }


with TemporaryDirectory() as tmp:
    src = Path(tmp) / "request.json"
    prior = Path(tmp) / "prior.json"
    copy = json.loads((examples / "vm-copy.json").read_bytes())
    commit = json.loads((examples / "vm-commit.json").read_bytes())
    first = compare(copy)
    assert first["status"] == "quota" and first["checkpoint"]["body"]["draft"] == [9, 1, 0, 255]
    birth = compare(commit, first)
    assert birth["child"]["checkpoint"]["body"]["tape"] == [9, 1, 0, 255]
    assert invoke(commit, invoke(copy), device=True) == birth
    assert compare(commit, birth)["status"] == "halted"
    assert compare(commit, birth["child"])["status"] == "quota"
    lanes = {
        "founder": copy,
        "fault": lane("fault", [(1, 1), (0, 0)]),
        "badstore": lane("badstore", [(2, 255), (0, 0)]),
        "incomplete": lane("incomplete", [(8, 0), (0, 0)]),
        "overflow": lane("overflow", [(7, 0), (7, 0), (0, 0)]),
        "loop": lane("loop", [(5, 0)], quantum=65536),
        "budget": lane("budget", [(5, 0)], budget=3),
        "wait": lane("wait", [(9, 0), (10, 12), (0, 0)]),
        "fifo": lane("fifo", [(9, 0), (10, 7), (9, 0), (10, 8), (0, 0)], inbox=range(64)),
        "edge": lane(
            "edge",
            [(3, 255), (2, 255), (1, 255), (6, 7), (4, 255), (6, 7), (3, 1), (10, 9), (0, 0)],
            tape=range(256),
        ),
        "long": lane("long", [(3, 1)] * 255 + [(0, 0)], quantum=255),
    }
    for i in range(256 - len(lanes)):
        name = f"private-{i}"
        lanes[name] = lane(name, [(3, i), (2, 0), (7, 0), (8, 0), (0, 0)])
    batch = {"kind": "vm-batch", "instances": lanes}
    before = compare(batch)
    rows = before["instances"]
    assert rows["founder"]["checkpoint"] == first["checkpoint"]
    for key in ("fault", "badstore"):
        assert rows[key]["status"] == "tape_fault"
    for key in ("overflow", "incomplete"):
        assert rows[key]["status"] == "copy_fault"
    assert rows["loop"]["checkpoint"]["body"]["used"] == 65536 and rows["loop"]["status"] == "quota"
    assert rows["budget"]["status"] == "exhausted"
    assert rows["wait"]["status"] == "waiting" and rows["wait"]["checkpoint"]["body"]["used"] == 0
    assert rows["edge"]["message"]["value"] == 0 and rows["fifo"]["message"]["value"] == 0
    for key, row in rows.items():
        if key.startswith("private-"):
            assert row["child"]["checkpoint"]["body"]["tape"] == [int(key.split("-")[1])]
    follow = {
        "kind": "vm-batch",
        "instances": {key: {**commit, "quantum": 65536} for key in reversed(lanes)},
    }
    follow["instances"]["wait"]["inbox"] = [191]
    after = compare(follow, before)["instances"]
    assert after["founder"]["child"] == birth["child"]
    assert after["wait"]["message"]["value"] == 191 and after["fifo"]["message"]["value"] == 1
    assert after["long"]["status"] == "halted" and after["loop"]["status"] == "exhausted"
    damaged = deepcopy(before)
    damaged["instances"]["wait"]["checkpoint"]["body"]["pc"] = 1
    for device in (False, True):
        invoke(follow, damaged, device=device, reject=True)
        invoke({**copy, "quantum": 2**64 - 1}, device=device, reject=True)
        invoke({"kind": "vm-batch", "instances": {"wrong": copy}}, device=device, reject=True)
        invoke(
            {**batch, "instances": {**lanes, "extra": lane("extra", [(0, 0)])}},
            device=device,
            reject=True,
        )
    if backend != "host-test":
        family = json.loads(
            subprocess.check_output(
                [cli, "project", "families", "--run", "SUB08", "--backend", backend], timeout=30
            )
        )[0]
        assert family["view"]["placement"]["dispatches"] == 2
        assert family["null_view"]["placement"]["dispatches"] == 1
Path(receipt).write_text(
    json.dumps(
        {
            "backend": backend,
            "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
            "cases": cases,
            "status": "passed",
        },
        indent=2,
    )
    + "\n"
)
