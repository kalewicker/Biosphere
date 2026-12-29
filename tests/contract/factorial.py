"""Independent 2 x 2 effects, cohort integrity, multiplicity and failure tests."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from fractions import Fraction as Q
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def project(*args, code=0):
    result = subprocess.run(
        [cli, "project", *args], check=False, capture_output=True, text=True, timeout=140
    )
    assert result.returncode == code, (args, result.stderr, result.stdout[-800:])
    return result.stderr if code == 2 else json.loads(result.stdout)


def verify(group, folder, phase):
    tests = group["analysis"]["tests"]
    assert group["valid"] == group["planned"] == 4
    assert not group["resolution"]["holm_can_start"]
    for i, b in enumerate(group["blocks"]):
        files = folder / f"{phase}-{i}"
        values = {}
        for arm in ["00", "01", "10", "11", "sham"]:
            data = json.loads((files / arm / "outcome.json").read_text())
            assert data["restore"] == b["restore"]
            events = data["runs"][0]["exchanges"]
            assert [e["tick"] for e in events if "probe" in e] == [
                t for flag, t in zip("11" if arm == "sham" else arm, [6, 10]) if flag == "1"
            ]
            values[arm] = (
                sum(Q(e["ports"]["fast/tank"]) for e in events if 10 <= e["tick"] <= 16) / 7
            )
        assert values["00"] == values["sham"]
        assert {k: str(v) for k, v in values.items()} == b["values"]
        u, v, w, x = (values[k] for k in ("00", "01", "10", "11"))
        assert b["simple_effects"] == {
            "A_at_B0": str(w - u),
            "A_at_B1": str(x - v),
            "B_at_A0": str(v - u),
            "B_at_A1": str(x - w),
        }
        assert b["effects"] == {
            "A": str((w + x - u - v) / 2),
            "B": str((v + x - u - w) / 2),
            "AB": str(x + u - v - w),
        }
    for term in ("A", "B", "AB"):
        vals = [Q(b["effects"][term]) for b in group["blocks"]]
        assert Q(tests[term]["estimate"]) == sum(vals) / 4
        extreme = sum(
            abs(sum(s * v for s, v in zip(signs, vals))) >= abs(sum(vals))
            for signs in product((-1, 1), repeat=4)
        )
        assert Q(tests[term]["two_sided_p"]) == Q(extreme, 16)
        gap = (sum(vals[2:]) - sum(vals[:2])) / 2
        mod = tests[term + "_moderation"]
        assert Q(mod["estimate"]) == gap
        assert Q(mod["two_sided_p"]) == Q(
            sum(abs(sum(pair) - sum(vals) / 2) >= abs(gap) for pair in combinations(vals, 2)), 6
        )
    ordered = sorted(tests.values(), key=lambda r: Q(r["two_sided_p"]))
    for i, row in enumerate(ordered):
        assert Q(row["holm_p"]) == min(
            1, max((6 - j) * Q(t["two_sided_p"]) for j, t in enumerate(ordered[: i + 1]))
        )
    assert tests["AB"]["estimate"] == "21/20"
    assert tests["AB_moderation"]["estimate"] == "-13/70"


def interrupted():
    from runtime.plugin import publish
    from runtime.project import Project

    lab = Project(root, cli.parent)
    lab.submit(path)
    spec.unlink()

    def halt(file, data):
        publish(file, data)
        if file.name == "discovery.json":
            raise RuntimeError("discovery committed")

    try:
        with patch("runtime.plugin.publish", halt):
            lab.run()
    except RuntimeError as e:
        assert str(e) == "discovery committed"
    else:
        raise AssertionError("missing discovery seal")
    folder = next(root.glob("attempts/*/result"))
    assert not list(folder.glob("confirmation*"))
    prior = {p: p.read_bytes() for p in folder.rglob("*.json")}
    assert lab.run()["tasks"][key]["state"] == "completed"
    assert all(p.read_bytes() == data for p, data in prior.items())
    return folder, lab.inspect(key)["attempts"][0]["report"]


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime import effects

    # Synthetic contrasts test the positive, null and opposite-direction paths.
    def synthetic(sign):
        return effects.analyze(
            [
                {
                    "stratum": "low" if i < 6 else "high",
                    "effects": {"A": str(sign * (1 + i // 6)), "B": "0", "AB": "0"},
                }
                for i in range(12)
            ]
        )

    positive = synthetic(1)
    assert effects.confirmed(positive, positive) == ["A", "A_moderation"]
    assert effects.confirmed(positive, synthetic(-1)) == []
    assert positive["tests"]["A_moderation"]["two_sided_p"] == "1/462"
    assert positive["tests"]["AB"]["holm_p"] == "1"
    base = tmp / "share/biosphere/sdk-templates/open-water"
    path = base / "factorial.json"
    spec = base / "factors.json"
    original = spec.read_text()
    root = tmp / "factorial"
    key = "factorial/timing"
    planned = project("plan", path)["tasks"][0]
    assert len({j["run_id"] for j in planned["jobs"]}) == 48
    large = json.loads(original)
    for i, phase in enumerate(("discovery", "confirmation")):
        large["cohorts"][phase] = {
            f"f{i}{j}": {"reserve": 24 + j + i * 10, "outlet": 1 + j % 2 * 4} for j in range(10)
        }
    spec.write_text(json.dumps(large))
    sized = project("plan", path)["tasks"][0]
    assert len(sized["jobs"]) == 120
    for limits in sized["resolution"].values():
        assert limits["holm_can_start"] and limits["min_moderation_p"] == "1/126"
    for error in ("overlap", "duplicate founder", "disjoint", "two founders", "integer"):
        design = json.loads(original)
        cohorts = design["cohorts"]
        if error == "overlap":
            design["factors"]["B"]["ticks"] = [6]
        elif error == "duplicate founder":
            cohorts["confirmation"]["c0"] = cohorts["discovery"]["d0"]
        elif error == "disjoint":
            cohorts["confirmation"]["d0"] = cohorts["confirmation"].pop("c0")
        elif error == "two founders":
            design["moderator"]["threshold"] = 6
        else:
            design["endpoint"]["first"] = 9
        spec.write_text(json.dumps(design))
        assert error in project("plan", path, code=2)
    spec.write_text(original)
    folder, report = interrupted()
    assert report["confirmed"] == [] and report["completed"] == 48
    assert [r["run_id"] for r in report["runs"]] == [j["run_id"] for j in planned["jobs"]]
    for phase, group in report["cohorts"].items():
        verify(group, folder, phase)
    # A flow replacement that exceeds the budget only in treated arms.
    design = json.loads(original)
    design["factors"]["A"] = {"ticks": [7], "edit": {"flow": "rain", "amount": "10"}}
    spec.write_text(json.dumps(design))
    bad = tmp / "bad"
    project("submit", bad, path)
    project("run", bad, code=1)
    failed = project("inspect", bad, key)["attempts"][0]["report"]
    assert failed["failed"] == 8 and failed["pending"] == 24
    assert failed["confirmed"] is None and all(
        c["analysis"] is None for c in failed["cohorts"].values()
    )
    assert all(r["state"] == "unstarted" for r in failed["runs"][24:])
    assert not list(bad.glob("attempts/*/result/confirmation*"))
    # A missing founder blocks its own cells. Confirmation is withheld separately.
    design = json.loads(original)
    design["cohorts"]["discovery"]["d0"] = {"reserve": 0, "outlet": 0}
    spec.write_text(json.dumps(design))
    lost = tmp / "lost"
    project("submit", lost, path)
    assert project("run", lost, code=1)["blocked_runs"] == 5
    result = project("inspect", lost, key)["attempts"][0]["report"]
    source, *children = result["runs"][:6]
    assert source["state"] == "failed" and result["blocked"] == 5
    assert all(r["state"] == "unstarted" and r["blocked_by"] == source["run_id"] for r in children)
    assert result["pending"] == 29 and result["confirmed"] is None
    assert all("blocked_by" not in r for r in result["runs"][6:])
    assert project("reindex", lost)["blocked_runs"] == 5
    shutil.rmtree(base)
    (root / "catalog.sqlite").unlink()
    project("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        for table, count in [("factorial_blocks", 8), ("factorial_tests", 12), ("runs", 48)]:
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (count,)
        assert db.execute("SELECT count(DISTINCT run) FROM exchanges").fetchone() == (48,)
    (folder / "discovery.json").write_text("{}")
    assert "changed evidence" in project("inspect", root, key, code=2)
