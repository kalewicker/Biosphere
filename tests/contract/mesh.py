"""Installed planar meshes, rejection receipts, project recovery and offline replay."""

import json
import math
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, "project", *args], capture_output=True, timeout=45, check=False)
    assert p.returncode == code, (args, p.stderr, p.stdout[-400:])
    return json.loads(p.stdout) if code != 2 else p.stderr.decode()


def reject(doc):
    with patch.object(Mesh, "project", side_effect=AssertionError("projection started")):
        try:
            Mesh(doc).run()
        except ValueError:
            return
    raise AssertionError("Invalid mesh accepted")


def invalid(doc):
    for pos in ([0, 0], [1, 0], [0, 1e-10], [0, -1], [float("nan"), 1]):
        bad = deepcopy(doc)
        bad["vertices"][2]["position"] = pos
        reject(bad)
    for face in ([0, 0, 2], [0, 2, 1], [0, 1, -1], [0, 1, 2**32], [0, True, 2]):
        reject(dict(doc, faces=[face]))
    for change in (
        {"dt": 0},
        {"steps": 4096},
        {"iterations": True},
        {"orientation": "any"},
        {"min_area": 1},
        {"min_length": 0},
    ):
        reject(dict(doc, **change))
    reject(dict(doc, faces=doc["faces"] * 2))
    edges = doc["constraints"]
    reject(dict(doc, constraints=edges[:-1]))
    reject(dict(doc, constraints=edges + [dict(edges[0], vertices=[1, 0])]))
    bad = deepcopy(doc)
    bad["vertices"][1].update(fixed=True, inverse_mass=0)
    reject(bad)


def large(doc):
    n = 4096
    vertices = [
        dict(doc["vertices"][0], position=[i, int(i > 0)], velocity=[0, 0]) for i in range(n)
    ]
    faces = [[0, i + 1, i] for i in range(1, n - 1)]
    edges = [{"vertices": [0, i], "rest": math.hypot(i, 1), "group": 0} for i in range(1, n)]
    edges.extend({"vertices": [i, i + 1], "rest": 1, "group": 1} for i in range(1, n - 1))
    fan = dict(doc, vertices=vertices, faces=faces, constraints=edges, iterations=1, steps=1)
    result = Mesh(fan).run()
    assert result["state"]["positions"][-1] == [4095, 1]
    assert result["geometry"]["areas"] == [0.5] * (n - 2)
    reject(dict(fan, vertices=vertices + [vertices[0]]))


def projection(doc, sheet):
    # Unit stretch error, inverse masses 1 and 3, two incident edges per vertex.
    weighted = deepcopy(dict(doc, steps=1, iterations=1, dt=1))
    for v in weighted["vertices"]:
        v["velocity"] = [0, 0]
    weighted["vertices"][1]["inverse_mass"] = 3
    weighted["constraints"][0]["rest"] = 1
    result = Mesh(weighted).run()
    assert result["state"]["positions"] == [[0.125, 0], [1.625, 0], [0, 1]]
    assert result["state"]["velocities"] == [[0.125, 0], [-0.375, 0], [0, 0]]
    assert result["passes"][0]["max_residual"] == 0.5
    assert result["passes"][0]["divisor"] == 2
    pinned = Mesh(sheet).run()
    assert not pinned["failure"] and len(pinned["passes"]) == 96
    assert pinned["state"]["positions"][:2] == [[0, 0], [2, 0]]
    assert all(p["fixed_pairs"] == 1 for p in pinned["passes"][::2])
    assert pinned["passes"][14]["max_residual"] < pinned["passes"][0]["max_residual"]
    shuffled = deepcopy(sheet)
    shuffled["constraints"].reverse()
    for edge in shuffled["constraints"]:
        edge["vertices"].reverse()
    assert Mesh(shuffled).run() == pinned
    # A pinned apex pushes vertex 2 through the base during a projection.
    flip = deepcopy(sheet)
    flip["vertices"][3].update(position=[0, 2], velocity=[0, 0], fixed=True, inverse_mass=0)
    flip["vertices"][2]["velocity"] = [0, 0]
    for edge in flip["constraints"]:
        edge["group"] = 1
        if edge["vertices"] == [2, 3]:
            edge.update(group=0, rest=3)
    failed = Mesh(flip).run()
    assert failed["failure"]["face_mask"] == [2, 0]
    assert failed["failure"]["iteration"] == 1 and len(failed["passes"]) == 1
    assert failed["state"]["tick"] == 0 and failed["state"]["positions"][2] == [0, 1]
    assert failed["failure"]["positions"][2] == [0, -1]
    collapse = deepcopy(weighted)
    collapse["vertices"][2]["velocity"] = [0, -1]
    rejected = Mesh(collapse).run()
    assert not rejected["passes"] and rejected["failure"]["edge_mask"] == [0, 1, 0]
    assert rejected["failure"]["face_mask"] == [1]
    assert rejected["state"]["velocities"][2] == [0, -1]
    return flip, failed


def check():
    source = examples / "mesh.json"
    doc = json.loads(source.read_bytes())
    invalid(doc)
    large(doc)
    result = call("mesh", source)
    assert result["state"]["positions"] == [[1, 2], [3, 2], [1, 3]]
    assert result["geometry"]["areas"] == [1]
    near = deepcopy(doc)
    for v in near["vertices"]:
        v["position"][0] += 1e12 - 2.25
    stopped = Mesh(near).run()
    one = Mesh(dict(near, steps=1)).run()
    assert stopped["failure"]["vertex_mask"] == [0, 1, 0]
    assert stopped["failure"]["tick"] == 2 and stopped["state"] == one["state"]
    assert stopped["state_sha256"] == one["state_sha256"] and stopped["passes"] == one["passes"]
    assert Mesh(near).run(one) == stopped
    assert result["geometry"]["lengths"] == [2, 1, math.sqrt(5)]
    assert all(r["max_residual"] == 0 for r in result["passes"])
    assert Mesh(dict(doc, orientation="cw", faces=[[0, 2, 1]])).run()["geometry"]["areas"] == [1]
    path = tmp / "model.json"
    path.write_text(json.dumps(dict(doc, steps=2)))
    prior = call("mesh", path)
    path.write_text(json.dumps(prior))
    assert call("mesh", source, path) == result
    prior["state"]["positions"][0][0] += 1
    path.write_text(json.dumps(prior))
    assert "Changed" in call("mesh", source, path, code=2)

    sheet = json.loads((examples / "mesh-sheet.json").read_bytes())
    flip, failed = projection(doc, sheet)
    path.write_text(json.dumps(flip))
    assert call("mesh", path, code=1) == failed
    manifest = json.loads((examples / "mesh-project.json").read_bytes())
    for item in manifest["tasks"]:
        item["input"] = str(examples / item["input"])
    manifest["tasks"].append({"id": "flip", "kind": "mesh", "input": str(path)})
    study = tmp / "study.json"
    study.write_text(json.dumps(manifest))
    root = tmp / "project"
    assert call("plan", study)["tasks"][0]["mesh_estimate"] == result["estimate"]
    call("submit", root, study)
    path.write_text(json.dumps(dict(doc, faces=[[0, 0, 2]])))
    assert "Repeated vertex" in call("plan", study, code=2)
    tasks = call("run", root, code=1)["tasks"]
    from runtime.publication import publish_report

    out = tmp / "interrupted"
    out.mkdir()
    (out / "report.pending").write_text("incomplete")
    publish_report("resume", out, failed, "Mesh")
    publish_report("verify", out, failed, "Mesh")
    assert json.loads((out / "report.json").read_bytes()) == failed
    assert (out / "report.json").stat().st_size <= failed["estimate"]["compact_report_bytes_bound"]
    try:
        publish_report("resume", out, result, "Mesh")
    except ValueError:
        pass
    else:
        raise AssertionError("Replaced rejected projection with another model")
    assert tasks["membrane/flip"]["state"] == "stopped"
    assert tasks["membrane/sheet"]["state"] == "completed"
    call("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM runs WHERE unit='mesh'").fetchone() == (3,)
        details = db.execute("SELECT details FROM runs WHERE state='stopped'").fetchone()[0]
        assert json.loads(details)["failure"]["face_mask"] == [2, 0]
    offline = tmp / "history"
    call("export", root, offline)
    assert call("history", offline, "membrane/flip")["attempts"][0]["report"] == failed
    assert call("history", offline, "membrane/triangle")["attempts"][0]["report"] == result


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.mesh.solver import Mesh

    cli = tmp / "bin/biosphere"
    examples = share / "examples"
    check()
