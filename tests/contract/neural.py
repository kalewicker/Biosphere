"""SUB09 compare FP32 device recurrence with the FP64 interpreter and exact split replay."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
fixture = json.loads(
    (Path(__file__).resolve().parents[2] / "examples/sparse-neural.json").read_bytes()
)
cases = []


def call(doc, previous=None, *, cpu=False, reject=False):
    src.write_text(json.dumps(doc))
    args = [cli, "substrate", src]
    if previous is not None:
        prior.write_text(json.dumps(previous))
        args.append(prior)
    if not cpu:
        if backend == "host-test":
            args = [worker, *args[2:]]
        else:
            args.extend(["--backend", backend])
    p = subprocess.run(args, capture_output=True, timeout=45, check=False)
    assert p.returncode == (2 if reject else 0), p.stderr
    if reject:
        assert not p.stdout
        return None
    return json.loads(p.stdout)


def compare(name, doc, previous=(None, None)):
    gpu = call(doc, previous[0])
    cpu = call(doc, previous[1], cpu=True)
    body = gpu["checkpoint"]["body"]
    reference = cpu["checkpoint"]["body"]
    assert body["profile"] == f"neural.sparse32.{backend}.v1"
    assert gpu["cancelled"] == cpu["cancelled"]
    for key in ("version", "rule", "tick", "clips", "since", "work", "next_unit", "next_edge"):
        assert body[key] == reference[key], key
    errors = [
        abs(a - b)
        for x, y in zip(gpu["activity"], cpu["activity"], strict=True)
        for a, b in zip(x, y, strict=True)
    ]
    errors.extend(abs(x - y) for x, y in zip(body["history"], reference["history"], strict=True))
    for group, fields in (("units", ("activity",)), ("edges", ("trace", "weight"))):
        for a, b in zip(body[group], reference[group], strict=True):
            assert a.keys() == b.keys()
            for key in a:
                if key in fields:
                    errors.append(abs(a[key] - b[key]))
                else:
                    assert a[key] == b[key]
    assert max(errors) <= 1e-5, (name, max(errors))
    place = gpu["placement"]
    n, m = len(body["units"]), len(body["edges"])
    assert place["backend"] == backend and place["operation"] == "neural.sparse32.v1"
    assert place["device"] and place["runtime"] and place["group_width"] > 0
    assert place["dispatches"] == len(doc["steps"]) + sum(
        "modulation" in s and m > 0 for s in doc["steps"]
    )
    assert place["delay_bytes"] == 4 * len(body["history"])
    assert place["device_buffer_bytes"] == 4 * (11 * n + 6 * m + 1) + place["delay_bytes"]
    cases.append(
        {
            "case": name,
            "placement": place,
            "max_absolute_error": max(errors),
            "checkpoint": gpu["checkpoint"]["sha256"],
        }
    )
    return gpu, cpu


with TemporaryDirectory() as tmp:
    src = Path(tmp) / "source.json"
    prior = Path(tmp) / "previous.json"
    trained, _ = compare("linear", fixture)
    assert trained["activity"] == [[0, 0.5], [-0.5, 0]]
    reversed_doc = deepcopy(fixture)
    for field in ("edges", "units"):
        reversed_doc["initial"][field].reverse()
    assert call(reversed_doc) == trained
    frozen = deepcopy(fixture)
    for s in frozen["steps"]:
        del s["modulation"]
    frozen["initial"]["edges"][0].update(weight=0.512345678912, trace=0.123456789)
    unchanged, _ = compare("frozen", frozen)
    assert unchanged["checkpoint"]["body"]["edges"] == sorted(
        frozen["initial"]["edges"], key=lambda e: e["to"]
    )
    delayed = deepcopy(frozen)
    edge = delayed["initial"]["edges"][0]
    edge.update(weight=0.5, delay=2)
    delayed["steps"] = delayed["steps"][:1]
    pending = compare("pending", delayed)
    resume = {"kind": "neural", "steps": delayed["steps"] * 2}
    delivered, _ = compare("delivery", resume, pending)
    assert delivered["activity"] == [[0, 0], [0, 0.5]]
    assert call({**delayed, "steps": delayed["steps"] * 3})["checkpoint"] == delivered["checkpoint"]
    call(resume, pending[0], cpu=True, reject=True)
    call(resume, pending[1], reject=True)
    damaged = deepcopy(pending[0])
    damaged["checkpoint"]["body"]["history"][0] = 0.1
    call(resume, damaged, reject=True)
    edit = {"remove_units": [], "remove_edges": [10], "units": [], "edges": [{**edge, "id": 21}]}
    call({**resume, "edit": edit}, pending[0], reject=True)
    edit["edges"][0]["trace"] = 0
    removed, _ = compare("replace", {**resume, "edit": edit}, pending)
    assert removed["cancelled"] == 1 and removed["activity"] == [[0, 0], [0, 0]]
    edit.update(remove_edges=[], edges=[{**edge, "id": 21, "delay": 63, "trace": 0}])
    wider = compare("expand", {"kind": "neural", "edit": edit, "steps": delayed["steps"]}, pending)
    edit.update(remove_edges=[21], edges=[])
    smaller, _ = compare(
        "shrink", {"kind": "neural", "edit": edit, "steps": delayed["steps"]}, wider
    )
    assert smaller["cancelled"] == 1 and smaller["activity"] == [[0, 0.5]]
    nonlinear = deepcopy(fixture)
    nonlinear["initial"]["units"][1].update(activation=1, alpha=0.375, bias=0.125, gain=0.7)
    nonlinear["initial"]["edges"][1].update(plastic=False, trace=0.123456789)
    nonlinear["initial"]["rule"]["high"] = 0.51
    nonlinear["steps"] = [
        {"input": [0.25, 0.5], "modulation": [0.5, 2]},
        {"input": [0.1, 0.2]},
    ] * 16
    full, _ = compare("mixed", nonlinear)
    assert full["checkpoint"]["body"]["clips"] > 0
    assert full["checkpoint"]["body"]["edges"][0]["trace"] == 0.123456789
    prefix = call({**nonlinear, "steps": nonlinear["steps"][:13]})
    suffix = call({"kind": "neural", "steps": nonlinear["steps"][13:]}, prefix)
    assert (
        suffix["checkpoint"] == full["checkpoint"]
        and prefix["activity"] + suffix["activity"] == full["activity"]
    )
    dense = deepcopy(fixture)
    dense["initial"]["edges"] = [
        {**edge, "id": i, "delay": 0, "weight": (1 if i % 2 else -1) / 4096} for i in range(4096)
    ]
    fan, _ = compare("fan_in", dense)
    assert fan["placement"]["max_fan_in"] == 4096
    dense["initial"]["edges"] = []
    isolated, _ = compare("isolated", dense)
    assert isolated["placement"]["max_fan_in"] == 0
    bad = deepcopy(fixture)
    bad["initial"]["edges"][0]["to"] = 999
    call(bad, reject=True)
    bad = deepcopy(fixture)
    bad["steps"][0]["input"][0] = 1e100
    call(bad, reject=True)
    if backend != "host-test":
        group = json.loads(
            subprocess.check_output(
                [cli, "project", "families", "--run", "SUB09", "--backend", backend], timeout=30
            )
        )[0]
        for view in ("view", "null_view"):
            assert (
                group[view]["placement"]["backend"] == backend
                and group[view]["max_state_error"] <= 1e-5
            )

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
