"""LIB03. Installed campaign, paired boundaries, independent balances and withheld claims."""

import json
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, fail=False):
    p = subprocess.run([cli, "project", *args], capture_output=True, timeout=90, check=False)
    if fail:
        assert p.returncode and not p.stdout
        return
    assert p.returncode == 0, (p.stderr, p.stdout[-500:])
    return json.loads(p.stdout)


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def stock(w):
    return sum(map(Q, w["field"])) + sum(Q(a["store"]) for a in w["agents"])


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import panel, world
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    recipe = share / "examples/resource-panel.json"
    doc = json.loads(recipe.read_text())
    config = doc["tasks"][0]["design"]
    identity = call("plan", recipe)["tasks"][0]["experiment"]
    custom = tmp / "panel.json"
    for edit in ({"loss": [2, 4], "offsets": [5, 4, 3, 2, 1, 0]}, {"boundary": 8}):
        doc["tasks"][0]["design"] = dict(config, **edit)
        custom.write_text(json.dumps(doc))
        assert (call("plan", custom)["tasks"][0]["experiment"] == identity) == ("loss" in edit)
    for edit in (
        {"loss": [0, 2]},
        {"offsets": [0] * 6},
        {"boundary": 24},
        {"boundary": True},
        {"arms": ["reference"]},
    ):
        doc["tasks"][0]["design"] = dict(config, **edit)
        custom.write_text(json.dumps(doc))
        call("plan", custom, fail=True)

    root = tmp / "campaign"
    call("submit", root, recipe)
    task = call("run", root)["tasks"]["resources/repair"]
    assert task["state"] == "completed"
    out = root / "attempts" / task["selected"] / "result"
    report = json.loads((out / "report.json").read_bytes())
    assert report["accounting"] == "passed" and report["design"] == config
    rows = {r["id"]: r for r in report["trials"]}
    assert len(rows) == 96 and Counter(r["branch"] for r in rows.values()) == {
        "model": 30,
        "damaged": 30,
        "sham": 30,
        "background": 6,
    }
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert dict(db.execute("select unit,count(*) from runs group by unit")) == {
            "model": 30,
            "damaged": 30,
            "sham": 30,
            "background": 6,
        }

    def load(key):
        data = json.loads((out / (key + ".json")).read_bytes())
        assert digest(data) == rows[key]["sha256"]
        return data

    fields = set()
    for offset in config["offsets"]:
        bg = load(f"{offset}-empty-background")
        assert not bg["states"][0]["agents"]
        fields.add(tuple(bg["states"][0]["field"]))
        for arm in ("reference", "constant", "shuffled", "frozen", "no_transport"):
            key = f"{offset}-{arm}"
            base = load(key + "-model")
            sham = load(key + "-sham")
            damaged = load(key + "-damaged")
            assert base["states"][0]["field"] == bg["states"][0]["field"]
            assert base["states"][12:] == sham["states"] and base["events"][12:] == sham["events"]
            assert sham["parent"] == damaged["parent"] and sham["parent"]["state_sha256"] == digest(
                base["states"][12]
            )
            assert [Q(x) * 2 for x in damaged["states"][0]["field"]] == list(
                map(Q, sham["states"][0]["field"])
            )
            changed = rows[key + "-damaged"]
            assert Q(changed["damage_loss"]) == stock(sham["states"][0]) - stock(
                damaged["states"][0]
            )
            assert (
                changed["processed_difference"]
                == changed["processed"] - rows[key + "-sham"]["processed"]
            )
            if arm == "reference":
                assert changed["shape_recovery_ticks"] == 4 and changed["processed_difference"] < 0
            if arm in ("frozen", "no_transport"):
                assert not changed["shape_displaced"] and changed["shape_recovery_ticks"] is None
            if arm == "no_transport":
                assert all(not e["transfers"] for e in base["events"])
            if arm == "constant":
                assert all(a["command"] == "1/8" for s in base["states"] for a in s["agents"])
            for trial in (base, sham, damaged):
                for old, new, e in zip(
                    trial["states"][:-1], trial["states"][1:], trial["events"], strict=True
                ):
                    processed = sum(a["tokens"] for a in new["agents"]) - sum(
                        a["tokens"] for a in old["agents"]
                    )
                    assert stock(old) + Q(81, 16) - processed == stock(new)
                    assert processed == e["ledger"]["processed"] and not Q(e["ledger"]["residual"])
    assert len(fields) == 6
    w = world.initial("reference")
    nxt, event = world.step(w)
    event["ledger"]["residual"] = 1
    reject(panel.check, w, nxt, event)
    event["ledger"]["residual"] = 0
    event["transfers"][0]["cell"] = 0
    reject(panel.check, w, nxt, event)
    # On recovery, finish a truncated set only if every existing file agrees.
    lost = out / "0-reference-sham.json"
    original = lost.read_bytes()
    lost.unlink()
    panel.panel(config, out, "resume")
    assert lost.read_bytes() == original
    lost.write_text("{}")
    reject(panel.panel, config, out, "resume")
    reject(panel.panel, config, out, "verify")
