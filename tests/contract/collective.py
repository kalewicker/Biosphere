"""Installed EVO08 transfer, context rescue and independent fusion controls."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(*args):
    return json.loads(subprocess.check_output([cli, "project", *args], timeout=15))


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import collective, population

    cli = tmp / "bin/biosphere"
    report = invoke("collective", share / "examples/collective.json")
    spec = report["spec"]
    arms = report["arms"]
    saved = tmp / "report.json"
    saved.write_text(json.dumps(report))
    assert invoke("collective", saved, "--verify")["verified"]
    assert arms["baseline"] == arms["sham"]
    expected = {
        "baseline": (True, 4, 1),
        "sham": (True, 4, 1),
        "whole": (True, 4, 1),
        "contact": (True, 4, 0),
        "shuffle": (False, 1, 0),
        "isolate": (False, 0, 0),
        "rescue": (True, 1, 0),
    }
    for k, arm in arms.items():
        population.verify(arm["history"])
        out = report["comparison"][k]
        assert (out["viable"], out["component_births"], out["organized_descendants"]) == expected[k]
        assert all(e["start"] < e["end"] for e in arm["edges"])
        assert all(f["tick"] == i for i, f in enumerate(arm["history"]["frames"], 1))
        final = arm["history"]["checkpoint"]["state"]
        assert final["stocks"]["pool"] + sum(a["store"] for a in final["agents"]) == 8 + len(
            arm["groups"][0]["members"]
        )
    whole = arms["whole"]
    assert whole["history"]["initial"] == arms["shuffle"]["history"]["initial"]
    assert whole["groups"][0] == arms["contact"]["groups"][0]
    assert whole["observer"][0] == arms["contact"]["observer"][0]
    assert len(arms["contact"]["observer"][1]["suppressed"]) == 4
    assert len(arms["contact"]["history"]["frames"][-1]["deaths"]) == 4
    first, second = whole["groups"]
    assert first["id"] != second["id"] and first["roles"] == second["roles"]
    assert second["members"] == [first["children"][k] for k in first["members"]]
    assert [e["kind"] for e in whole["edges"]].count("contribution") == 4
    assert arms["isolate"]["observer"][0]["received"] == {}
    assert arms["rescue"]["observer"][0]["received"]["a"][0]["value"] == ord("D")
    merger = report["merger"]
    for case in [merger["intact"], merger["retired"], *merger["withdrawal"].values()]:
        population.verify(case["history"])
        assert all(e["kind"] != "fission" for e in case["edges"])
    assert merger["required_stores"] == ["a", "b"]
    assert merger["intact"]["durable"] and merger["intact"]["transmitted"] == ["a", "b"]
    assert not merger["retired"]["durable"] and not merger["retired"]["transmitted"]
    assert all(m["durable"] and not m["transmitted"] for m in merger["withdrawal"].values())
    # Rotation preserves directed adjacency. Shortage separates topology from function.
    rotated = collective.evaluate(dict(spec, shuffle=["d", "a", "b", "c"], grant=1))
    assert rotated["comparison"]["shuffle"] == whole["outcome"]
    assert rotated["merger"]["required_stores"] == []
    limited = collective.evaluate(dict(spec, pool=4, grant=3))
    assert limited["comparison"]["whole"] == arms["contact"]["outcome"]
    assert limited["merger"]["intact"]["durable"] and not limited["merger"]["intact"]["transmitted"]
    for key, value in (
        ("shuffle", ["a"] * 4),
        ("merge", ["a", "a"]),
        ("pool", -1),
        ("members", dict(spec["members"], b="A")),
    ):
        reject(collective.evaluate, dict(spec, **{key: value}))
    for field in ("observer", "groups", "edges", "history", "merger", "comparison"):
        bad = deepcopy(report)
        if field in ("merger", "comparison"):
            bad[field].clear()
        else:
            bad["arms"]["whole"][field].clear()
        saved.write_text(json.dumps(bad))
        reject(collective.run, saved, True)
