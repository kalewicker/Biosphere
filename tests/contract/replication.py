"""Installed founder blocks, independent inference and conservative failure handling."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from fractions import Fraction as Q
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def randomization_p(values, shift):
    centered = [v - shift for v in values]
    threshold = abs(sum(centered))
    extreme = sum(
        abs(sum(s * d for s, d in zip(signs, centered))) >= threshold
        for signs in product((-1, 1), repeat=len(values))
    )
    return Q(extreme, 2 ** len(values))


def verify(values, stats):
    assert Q(stats["mean_difference"]) == sum(values) / len(values)
    assert stats["pairs"] == len(values)
    assert stats["assignments"] == 2 ** len(values)
    assert (
        randomization_p(values, 0)
        == Q(stats["two_sided_p"])
        == Q(stats["extreme"], stats["assignments"])
    )
    lo, hi = stats["constant_shift_95"]
    if len(values) < 6:
        assert lo is None and hi is None
    else:
        for limit, direction in [(Q(lo), -1), (Q(hi), 1)]:
            assert randomization_p(values, limit) > Q(1, 20)
            assert randomization_p(values, limit + Q(direction, 1000000)) <= Q(1, 20)


def project(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, check=False, timeout=90
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-500:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def save(**change):
    spec.write_text(json.dumps(dict(design, **change)))


def run_with_recovery():
    from runtime.plugin import publish
    from runtime.project import Project

    lab = Project(root, cli.parent)
    lab.submit(path)
    spec.unlink()

    def stop(file, data):
        publish(file, data)
        if file.parts[-3:] == ("block-1", "treatment", "10.json"):
            raise RuntimeError("interrupted")

    try:
        with patch("runtime.plugin.publish", stop):
            lab.run()
    except RuntimeError as exc:
        assert str(exc) == "interrupted"
    else:
        raise AssertionError("missed interruption")
    previous = {p: p.read_bytes() for p in root.glob("attempts/*/result/**/*.json")}
    t = lab.run()["tasks"][key]
    assert t["state"] == "completed" and t["attempts"][0]["recoveries"] == 1
    assert previous and all(p.read_bytes() == data for p, data in previous.items())
    return lab.inspect(key)["attempts"][0]


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime.replication import inference

    for vector in ([0, 0], [-2, 1, 1, 0, 0, 0], [3] * 6, [-7, -5, -3, 0, 2, 4, 6, 8]):
        vals = list(map(Q, vector))
        verify(vals, inference(vals))
    assert inference([Q(1)] * 12)["assignments"] == 4096
    base = tmp / "share/biosphere/sdk-templates/open-water"
    spec = base / "design.json"
    path = base / "replicated.json"
    design = json.loads(spec.read_text())
    key = "replicated/valve"
    root = tmp / "good"
    founders = design["founders"]
    for change, msg in [
        ({"ticks": [6, 6]}, "increasing"),
        ({"ticks": [6, 9]}, "local update"),
        ({"founders": {"a": founders["f0"], "b": founders["f0"]}}, "distinct"),
        ({"endpoint": dict(design["endpoint"], last=20)}, "integer"),
        ({"seed": True}, "integer"),
    ]:
        save(**change)
        assert msg in project("plan", path, code=2)
    save()
    planned = project("plan", path)["tasks"][0]
    assert len({j["run_id"] for j in planned["jobs"]}) == 24
    save(seed=1)
    alternate = project("plan", path)["tasks"][0]
    assert alternate["study"] != planned["study"]
    assert [j["arm"] for j in alternate["jobs"]] != [j["arm"] for j in planned["jobs"]]
    save(founders=dict(reversed(list(founders.items()))))
    assert project("plan", path)["tasks"][0] == planned
    attempt = run_with_recovery()
    result = attempt["report"]
    assert result["completed"] == 24 and result["planned_pairs"] == result["valid_pairs"] == 6
    assert len({b["restore"]["sha256"] for b in result["blocks"]}) == 6
    assert result["design"] == design
    diffs = []
    for i, b in enumerate(result["blocks"]):
        assert b["assignment"] == {
            j["slot"]: j["arm"] for j in planned["jobs"][4 * i + 1 : 4 * i + 3]
        }
        folder = root / attempt["path"] / "result" / f"block-{i}"
        raw = json.loads((folder / "outcome.json").read_text())
        means = []
        for arm in raw["runs"]:
            events = arm["exchanges"]
            assert [e["tick"] for e in events if "probe" in e] == (
                [] if arm["arm"] == "control" else [6, 12]
            )
            means.append(sum(Q(e["ports"]["fast/tank"]) for e in events if e["tick"] >= 10) / 7)
        assert means[0] == means[1]
        diffs.append(means[2] - means[0])
        assert str(diffs[-1]) == b["difference"]
    verify(diffs, result["inference"])
    assert result["inference"]["two_sided_p"] == "1/32"

    # One failed parent and two over-budget treatments. Keep every planned run.
    save(
        founders={"a": {"reserve": 0, "outlet": 0}, "b": founders["f1"], "c": founders["f2"]},
        ticks=[7, 11],
        edit={"flow": "rain", "amount": "4"},
    )
    bad = tmp / "bad"
    project("submit", bad, path)
    assert project("run", bad, code=1)["blocked_runs"] == 3
    failed = project("inspect", bad, key)["attempts"][0]["report"]
    assert failed["inference"] is None and len(failed["runs"]) == 12
    blocked = [r for r in failed["runs"] if "blocked_by" in r]
    assert failed["blocked"] == len(blocked) == 3
    assert {r["arm"] for r in blocked} == {"control", "sham", "treatment"}
    assert {r["blocked_by"] for r in blocked} == {
        r["run_id"] for r in failed["runs"] if r["arm"] == "source" and r["state"] == "failed"
    }
    assert failed["pending"] == 3 and failed["failed"] == 3 and failed["valid_pairs"] == 0
    assert [b["error"] for b in failed["blocks"]] == ["source failed", "arm failed", "arm failed"]
    assert sum(r["state"] == "unstarted" for r in failed["runs"]) == 3
    assert any("flow budget" in a["reason"] for a in failed["attempts"])

    # Ignore a founder parameter to force aliasing at the branch point.
    provider = base / "plant.py"
    provider.write_text(provider.read_text().replace('str(config["reserve"])', '"28"'))
    save(founders={"a": founders["f0"], "b": dict(founders["f0"], reserve=29), "c": founders["f2"]})
    dup = tmp / "duplicate"
    project("submit", dup, path)
    project("run", dup, code=1)
    alias = project("inspect", dup, key)["attempts"][0]["report"]
    assert alias["completed"] == 12 and alias["valid_pairs"] == 2 and alias["inference"] is None
    assert alias["blocks"][1]["error"] == "duplicate founder checkpoint"
    shutil.rmtree(base)
    for folder, count in [(root, 1), (bad, 0), (dup, 0)]:
        (folder / "catalog.sqlite").unlink()
        project("reindex", folder)
        with closing(sqlite3.connect(folder / "catalog.sqlite")) as db:
            assert db.execute("SELECT count(*) FROM inference").fetchone() == (count,)
            assert db.execute("SELECT count(*) FROM founder_pairs").fetchone() == (
                (6 if count else 3),
            )
            if count:
                assert (
                    json.loads(db.execute("SELECT details FROM inference").fetchone()[0])
                    == result["inference"]
                )
                assert db.execute("SELECT count(DISTINCT run) FROM exchanges").fetchone() == (24,)
