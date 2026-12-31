"""SUB05 physical device contract. Compare with exhaustive forces and FP64 trajectories."""

import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
root = Path(__file__).resolve().parents[2]
request = json.loads((root / "examples/particles.json").read_bytes())
limits = {"force": 1e-5, "position": 1e-5, "velocity": 1e-5, "momentum": 1e-5}
cases = []


def call(*args, reject=False):
    p = subprocess.run([cli, *args], capture_output=True, timeout=45, check=False)
    assert p.returncode == (2 if reject else 0), (p.stderr, p.returncode)
    if reject:
        assert not p.stdout
        return p.stderr.decode()
    return json.loads(p.stdout)


def run(doc, previous=None, device=True, reject=False):
    path = tmp / "request.json"
    path.write_text(json.dumps(doc))
    args = ["substrate", path]
    if previous:
        prior = tmp / "previous.json"
        prior.write_text(json.dumps(previous))
        args.append(prior)
    if device:
        args.extend(["--backend", backend])
    return call(*args, reject=reject)


def oracle(world):
    bodies = world["bodies"]
    bonds = {tuple(sorted([b["a"], b["b"]])): b for b in world["bonds"]}
    pairs = []
    forces = {b["id"]: [0.0, 0.0] for b in bodies}
    for a in bodies:
        for b in bodies:
            if a["id"] >= b["id"]:
                continue
            ids = a["id"], b["id"]
            delta = [y - x for x, y in zip(a["position"], b["position"], strict=True)]
            if world["periodic"]:
                delta = [math.remainder(x, w) for x, w in zip(delta, world["extent"], strict=True)]
            d = math.hypot(*delta)
            f = 0.0
            if d <= world["cutoff"]:
                pairs.append(list(ids))
                f = min(0.0, d - a["radius"] - b["radius"]) * min(a["stiffness"], b["stiffness"])
            if ids in bonds:
                spring = bonds[ids]
                f += (d - spring["rest"]) * spring["stiffness"]
            for axis, x in enumerate(delta):
                force = f * (x / d if d else int(axis == 0))
                forces[ids[0]][axis] += force
                forces[ids[1]][axis] -= force
    return sorted(pairs), [forces[b["id"]] for b in bodies]


def error(a, b):
    return max(abs(x - y) for p, q in zip(a, b, strict=True) for x, y in zip(p, q, strict=True))


def momentum(bodies):
    return [sum(b["mass"] * b["velocity"][i] for b in bodies) for i in range(2)]


def check(label, doc):
    ref = run(doc, device=False)
    result = run(doc)
    place = result["placement"]
    assert place["backend"] == backend and place["device"] and place["runtime"]
    assert place["operation"] == "particle.force32.v1"
    steps = doc["steps"]
    assert steps <= place["dispatches"] <= 2 * steps
    world = doc["initial"]
    n = len(world["bodies"])
    assert place["device_buffer_bytes"] <= 4 * (
        8 * (world["pair_cap"] + len(world["bonds"])) + 5 * n + 1
    )
    pairs, forces = oracle(world)
    observed = result["first_interaction"]
    assert observed["pairs"] == pairs
    errors = {"force": error(observed["forces"], forces), "position": 0.0}
    assert result["ids"] == ref["ids"]
    for a, b in zip(result["frames"], ref["frames"], strict=True):
        assert all(a.get(k) == b.get(k) for k in ("pairs", "coincident", "tick"))
        errors["position"] = max(errors["position"], error(a["positions"], b["positions"]))

    def bodies(row):
        return row["checkpoint"]["body"]["world"]["bodies"]

    errors["velocity"] = error(*[[b["velocity"] for b in bodies(r)] for r in (result, ref)])
    errors["momentum"] = error([momentum(world["bodies"])], [momentum(bodies(result))])
    assert all(errors[k] <= v for k, v in limits.items()), (label, errors)
    prefix = run(dict(doc, steps=steps // 2))
    suffix = run({"kind": "particle", "steps": steps - steps // 2}, prefix)
    assert suffix["checkpoint"] == result["checkpoint"]
    assert prefix["frames"][:-1] + suffix["frames"] == result["frames"]
    cases.append(
        {
            "name": label,
            "placement": place,
            "pairs": len(pairs),
            "errors": errors,
            "steps": steps,
            "checkpoint_sha256": result["checkpoint"]["sha256"],
            "resume": "exact",
        }
    )
    return result


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    baseline = check("seam", request)
    null = deepcopy(request)
    null["initial"]["periodic"] = False
    assert check("fixed", null)["placement"]["dispatches"] == null["steps"]
    cloud = deepcopy(request)
    w = cloud["initial"]
    w.update(dt=0.001, pair_cap=136, cutoff=1.3)
    w["bodies"] = [
        dict(
            w["bodies"][0],
            id=2**55 + i,
            position=[0.3 + 0.42 * (i % 5), 0.7 + 0.4 * (i // 5)],
            mass=1 + i % 3,
            radius=0.32,
        )
        for i in range(17)
    ]
    w["bonds"] = [{"a": 2**55, "b": 2**55 + 16, "rest": 1.0, "stiffness": 1.25}]
    normal = check("17 bonded", cloud)
    w["bodies"].reverse()
    reverse = check("permuted", cloud)
    assert all(
        a["positions"] == b["positions"][::-1]
        for a, b in zip(normal["frames"], reverse["frames"], strict=True)
    )
    w["bonds"] = []
    for b in w["bodies"]:
        b["position"] = [1, 1]
    assert check("coincident", cloud)["frames"][0]["coincident"] == 136
    w["pair_cap"] = 135
    assert "pair budget exceeded" in run(cloud, reject=True)
    for mass in (0, -1):
        bad = deepcopy(request)
        bad["initial"]["bodies"][0]["mass"] = mass
        assert "invalid particle" in run(bad, reject=True)
    more = {"kind": "particle", "steps": 1}
    run(more, baseline, device=False, reject=True)
    run(more, run(request, device=False), reject=True)
    baseline["checkpoint"]["body"]["tick"] = 0
    run(more, baseline, reject=True)
    row = call("project", "families", "--run", "SUB05", "--backend", backend)[0]
    assert row["backend"] == backend and "pair budget exceeded" in row["diagnostic"]
    assert row["view"]["resources"]["plan"]["buffers"]["device"] == 160

Path(receipt).write_text(
    json.dumps(
        {
            "schema": "biosphere.particle.force32.v1",
            "limits": limits,
            "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
            "cases": cases,
            "negative_cases": 6,
            "status": "passed",
        },
        indent=2,
    )
    + "\n"
)
