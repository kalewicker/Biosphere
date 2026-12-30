"""LIB04 installed project templates, paired evidence and selection recovery."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def check_pairs(out, mode):
    with closing(sqlite3.connect(out / "archive.sqlite")) as db:
        events = [
            (kind, json.loads(payload))
            for kind, payload in db.execute("SELECT kind,payload FROM events ORDER BY seq")
        ]
    boundary = next(i for i, (kind, _) in enumerate(events) if kind == "policy")
    assert [r["seed"] for k, r in events[:boundary] if k == "result"] == [101, 102] * 8
    rows = [r for k, r in events[boundary:] if k == "result"]
    assert len(rows) == 18
    changed = 0
    for parent, control, edit in zip(rows[::3], rows[1::3], rows[2::3], strict=True):
        assert control["parent"] == edit["parent"] == parent["id"]
        assert parent["seed"] in [201, 202]
        assert control["data"] == parent["data"][8 * 512 :]
        a, b = (bytes.fromhex(r["data"][:512]) for r in (control, edit))
        if mode == "shuffle":
            assert sum(a) == sum(b) == edit["edit"]["live"]
            assert edit["edit"]["unchanged"] == (a == b)
        else:
            assert [i for i in range(256) if a[i] != b[i]] == [136]
        changed += a != b
    assert changed


def main(tmp):
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = prefix / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from discovery import e07

    def project(*args, reject=False):
        p = subprocess.run(
            [prefix / "bin/biosphere", "project", *args],
            cwd=tmp,
            check=False,
            capture_output=True,
            text=True,
        )
        if reject:
            assert p.returncode and "overlapping seeds" in p.stderr, p.stderr
            return None
        assert p.returncode == 0, p.stderr + p.stdout[:500]
        return json.loads(p.stdout)

    experiments = set()
    for name in ["full", "explore", "held-out", "paired-null"]:
        manifest = tmp / (name + ".json")
        manifest.write_bytes((share / "examples/research" / manifest.name).read_bytes())
        task = project("plan", manifest)["tasks"][0]
        experiments.add(task["experiment"])
        if name == "full":
            assert "discovery_budget" not in task
            continue
        doc = json.loads(manifest.read_text())
        design = doc["tasks"][0]["design"]
        root = tmp / name
        project("submit", root, manifest)
        if design["validation_seeds"]:
            design["validation_seeds"][0] = 101
            manifest.write_text(json.dumps(doc))
            project("plan", manifest, reject=True)
            design["validation_seeds"][0] = 201
        manifest.unlink()
        attempt = project("run", root)["tasks"][task["key"]]["attempts"][0]
        out = root / "attempts" / attempt["id"] / "result"
        report = e07.run(out, "verify", design=design)
        assert report["budget"] == task["discovery_budget"]
        assert report["completed_updates"] == report["budget"]["updates"]
        assert attempt["counts"]["trial complete"] == (16 if name == "explore" else 34)
        if name == "explore":
            assert report["picks"] == []
        else:
            assert [p["policy"] for p in report["picks"]] == ["diversity", "random", "low_score"]
            check_pairs(out, design["intervention"])
    assert len(experiments) == 4

    worker = prefix / "bin/biosphere-rules"
    interrupted = tmp / "interrupted"

    def stop(count):
        if count == 2:
            raise InterruptedError

    try:
        e07.run(interrupted, "run", worker, stop, design)
    except InterruptedError:
        pass
    else:
        raise AssertionError("missing interruption")
    try:
        e07.run(interrupted, "resume", worker, design=dict(design, master_seed=2))
    except ValueError:
        pass
    else:
        raise AssertionError("accepted changed design")
    assert e07.run(interrupted, "resume", worker, design=design) == report

    evaluate = e07.evaluate

    def fail_parent(worker, rule, initial, steps):
        if steps == 24:
            return {"reason": "fixture"}
        return evaluate(worker, rule, initial, steps)

    with patch.object(e07, "evaluate", fail_parent):
        failed = e07.run(tmp / "failed", "run", worker, design=design)
    assert failed["counts"] == {"complete": 16, "failed": 6, "blocked": 12, "unstarted": 0}
    assert e07.run(tmp / "failed", "verify", design=design) == failed
    with patch.object(e07, "evaluate", return_value={"reason": "fixture"}):
        missing = e07.run(tmp / "missing", "run", worker, design=design)
    assert missing["counts"] == {"complete": 0, "failed": 16, "blocked": 0, "unstarted": 18}
    assert not missing["picks"]
    for change in [
        {
            "initial_live": 1,
            "rules": 2,
            "discovery_seeds": list(range(200)),
            "validation_seeds": [],
            "intervention": "none",
            "per_policy": 0,
        },
        {"rules": 2},
        {"rules": 64, "discovery_seeds": list(range(8))},
        {"initial_live": True},
        {"per_policy": 0},
        {"intervention": "unknown"},
    ]:
        try:
            e07.templates.plan(dict(design, **change))
        except ValueError:
            continue
        raise AssertionError(change)


with TemporaryDirectory() as folder:
    main(Path(folder))
