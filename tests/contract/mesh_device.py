"""SUB11 device correction, replay, pinned sheets and rejected geometry."""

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
sys.path.insert(0, str(root))
from engines.mesh.device import session
from engines.mesh.solver import Mesh
from runtime import spatial

triangle = json.loads((root / "examples/mesh.json").read_bytes())
sheet = json.loads((root / "examples/mesh-sheet.json").read_bytes())
cases = []


def solve(doc, previous=None):
    with session(worker, backend) as provider:
        return Mesh(doc).run(previous, provider)


def error(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        return max(error(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return max((error(a, b) for a, b in zip(actual, expected, strict=True)), default=0)
    if isinstance(expected, float):
        return abs(actual - expected)
    assert actual == expected
    return 0


def check(name, doc):
    gpu = solve(doc)
    cpu = Mesh(doc).run()
    placement = gpu["placement"]
    assert placement["dispatches"] == 2 * len(cpu["passes"])
    assert placement["device_buffer_bytes"] <= 4 * (
        12 * len(doc["constraints"]) + 5 * len(doc["vertices"]) + 1
    )
    for i, v in enumerate(doc["vertices"]):
        if v["fixed"]:
            assert gpu["state"]["positions"][i] == v["position"]
    difference = max(error(gpu[k], cpu[k]) for k in ("state", "passes", "geometry", "failure"))
    assert difference <= 1e-5, (name, difference)
    cases.append(
        {
            "case": name,
            "placement": placement,
            "state": gpu["state_sha256"],
            "max_absolute_error": difference,
            "failure": None
            if not gpu["failure"]
            else {
                k: gpu["failure"][k]
                for k in ("tick", "iteration", "group", "face_mask", "edge_mask", "vertex_mask")
            },
        }
    )
    return gpu


translated = check("translation", triangle)
assert translated["geometry"]["areas"] == [1] and translated["state"]["positions"] == [
    [1, 2],
    [3, 2],
    [1, 3],
]
pinned = check("pinned", sheet)
assert pinned["passes"][0]["fixed_pairs"] == 1
prefix = solve(dict(sheet, steps=2))
assert solve(sheet, prefix) == pinned
permuted = deepcopy(sheet)
permuted["constraints"].reverse()
for e in permuted["constraints"]:
    e["vertices"].reverse()
assert solve(permuted) == pinned
weighted = deepcopy(dict(triangle, steps=1, iterations=1, dt=1))
for v in weighted["vertices"]:
    v["velocity"] = [0, 0]
weighted["vertices"][1]["inverse_mass"] = 3
weighted["constraints"][0]["rest"] = 1
assert check("weighted", weighted)["state"]["positions"] == [[0.125, 0], [1.625, 0], [0, 1]]
fixed = deepcopy(weighted)
for v in fixed["vertices"]:
    v.update(inverse_mass=0, fixed=True)
assert check("fixed", fixed)["passes"][0]["fixed_pairs"] == 3
collapse = deepcopy(weighted)
collapse["vertices"][2]["velocity"] = [0, -1]
assert check("collapse", collapse)["failure"]["edge_mask"] == [0, 1, 0]
flip = deepcopy(sheet)
flip["vertices"][3].update(position=[0, 2], velocity=[0, 0], fixed=True, inverse_mass=0)
flip["vertices"][2]["velocity"] = [0, 0]
for e in flip["constraints"]:
    e["group"] = 1
    if e["vertices"] == [2, 3]:
        e.update(group=0, rest=3)
failed = check("inversion", flip)
assert failed["state"]["tick"] == 0 and failed["failure"]["face_mask"] == [2, 0]
assert failed["failure"]["positions"][2] == [0, -1]
near = deepcopy(triangle)
for v in near["vertices"]:
    v["position"][0] += 1e12 - 2.25
stopped = check("rollback", near)
assert stopped["state"]["tick"] == 1 and stopped["failure"]["vertex_mask"] == [0, 1, 0]
for bad in (stopped, Mesh(dict(sheet, steps=2)).run(), dict(prefix, passes=[])):
    try:
        solve(near if bad is stopped else sheet, bad)
    except ValueError:
        continue
    raise AssertionError("Accepted a changed, rejected or mixed-profile checkpoint")

n = 4096
fan = dict(
    triangle,
    steps=1,
    iterations=1,
    vertices=[
        dict(triangle["vertices"][0], position=[i, int(i > 0)], velocity=[0, 0]) for i in range(n)
    ],
    faces=[[0, i + 1, i] for i in range(1, n - 1)],
    constraints=[{"vertices": [0, i], "rest": math.hypot(i, 1), "group": 0} for i in range(1, n)]
    + [{"vertices": [i, i + 1], "rest": 1, "group": 1} for i in range(1, n - 1)],
)
assert check("fan", fan)["passes"][0]["divisor"] == n - 1
for row in ([0, 3, 1, 1, 1, 0, 1, 1], [0, 1, 1, 1, 0, 0, 1, 1], [0, 1, 1, 1, 1, 0, -1, 1]):
    p = subprocess.run(
        [worker],
        input=json.dumps([3, [row]]),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert p.returncode == 2 and len(p.stdout.splitlines()) == 1

if backend != "host-test":
    with TemporaryDirectory() as folder:
        path = Path(folder) / "mesh.json"
        prior = Path(folder) / "previous.json"
        prior.write_text(json.dumps(prefix))
        command = [cli, "project", "mesh", path]
        flags = ["--backend", backend]
        path.write_text(json.dumps(sheet))
        assert json.loads(subprocess.check_output([*command, prior, *flags], timeout=30)) == pinned
        path.write_text(json.dumps(flip))
        p = subprocess.run([*command, *flags], capture_output=True, timeout=30, check=False)
        assert p.returncode == 1 and json.loads(p.stdout) == failed
        prior.write_bytes(p.stdout)
        _, replayed = spatial.load(prior, Path(cli).parent)
        assert replayed == failed and spatial.Surface(replayed, True).faces[0].mask == 2
        replayed["failure"]["face_mask"][0] = 0
        prior.write_text(json.dumps(replayed))
        try:
            spatial.load(prior, Path(cli).parent)
        except ValueError as exc:
            assert "replay mismatch" in str(exc)
        else:
            raise AssertionError("Altered mask accepted")
        group = json.loads(
            subprocess.check_output(
                [cli, "project", "families", "--run", "SUB11", *flags], timeout=30
            )
        )[0]
        assert group["view"]["placement"] == translated["placement"]
        assert group["null_view"]["placement"]["backend"] == backend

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
