"""DIS01. Validate the realized design, then resume without any source inputs."""

import itertools
import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
EX = CLI.parents[1] / "share/biosphere/examples"
if not (EX / "design.json").exists():
    EX = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0):
    result = subprocess.run([CLI, "project", *args], capture_output=True, timeout=45, check=False)
    assert result.returncode == code, (args, result.stderr, result.stdout[-300:])
    return json.loads(result.stdout) if code != 2 else result.stderr.decode()


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    manifest = folder / "batch.json"
    source = folder / "field.yaml"
    source.write_bytes((EX / "gray-scott.yaml").read_bytes())
    doc = json.loads((EX / "design.json").read_bytes())
    search = doc["design"]
    search["recipe"] = source.name
    doc["limits"]["disk_mib"] = 1024
    width = "/model/parameters/width"
    height = "/model/parameters/height"
    feed = "/model/parameters/feed"
    kill = "/model/parameters/kill"

    def save(design):
        manifest.write_text(json.dumps({**doc, "design": design}))
        return manifest

    axes = {width: [9, 11, 13], height: [7, 8, 9, 10], feed: [0.02, 0.03]}
    grid = {"method": "grid", "axes": axes, "recipe": source.name}
    points = call("plan", save(grid))["tasks"]
    expected = list(itertools.product(*(axes[k] for k in sorted(axes))))
    assert len(points) == 24
    assert [tuple(t["overrides"][k] for k in sorted(axes)) for t in points] == expected
    assert len({t["study"] for t in points}) == 24
    assert points == call("plan", save({**grid, "axes": dict(reversed(axes.items()))}))["tasks"]

    invalid = folder / "invalid"
    for bad in (
        {k: v for k, v in search.items() if k != "count"},
        {**search, "count": 0},
        {**search, "count": 1025},
        {**grid, "axes": {width: list(range(9, 49)), height: list(range(7, 47))}},
        {**grid, "axes": {width: [9, 9]}},
        {**grid, "axes": {height: [7, 1]}},
        {**search, "axes": {kill: {"kind": "log", "min": 0, "max": 1}}},
    ):
        call("submit", invalid, save(bad), code=2)
        assert not invalid.exists()

    repeated = {**search, "axes": {width: {"kind": "categorical", "values": [9]}}, "count": 2}
    assert call("plan", save(repeated))["tasks"][1]["proposal"]["duplicate_of"] == "point-0000"
    first = call("plan", save(search))["tasks"]
    assert len(first) == 6
    assert math.isclose(first[0]["overrides"][feed], 0.025315540435165252, abs_tol=1e-16, rel_tol=0)
    assert math.isclose(first[0]["overrides"][kill], 0.04158235569592647, rel_tol=1e-14)
    assert first[0]["overrides"][width] == 9
    narrower = {**search, "axes": {feed: search["axes"][feed]}}
    assert [t["overrides"][feed] for t in first] == [
        t["overrides"][feed] for t in call("plan", save(narrower))["tasks"]
    ]
    doc["limits"]["slots"] = 1
    assert call("plan", save(search))["tasks"] == first
    doc["limits"]["slots"] = 2
    project = folder / "project"
    bound = call("submit", project, save(search))
    assert bound == call("submit", project, manifest)
    partial = call("run", project, "--limit", "2", code=1)["tasks"]
    assert sum(t["state"] == "completed" for t in partial.values()) == 2
    source.unlink()
    manifest.unlink()
    final = call("resume", project)
    assert final == call("resume", project)
    for t in first:
        row = final["tasks"][t["key"]]
        assert row["overrides"] == t["overrides"] and row["state"] == "completed"
        assert len(row["attempts"]) == 1
        if partial[t["key"]]["attempts"]:
            assert partial[t["key"]] == row
        lock = project / "attempts" / row["selected"] / "result/study.lock.json"
        assert json.loads(lock.read_bytes())["study_sha256"] == t["study"]
