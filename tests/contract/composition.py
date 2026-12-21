"""Independent replay, assembly checks, component failures and checkpoint continuity."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, check=False, timeout=30
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-800:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def reference():
    heights = [0, 0, 16, 0, 16, 0, 0]
    history = []
    fired = []
    last = -5
    for tick in range(25):
        if tick:
            feed = sum(heights) < 43 and tick >= last + 5
            if tick in (6, 12):
                heights[0] += 3
            if feed:
                fired.append(tick)
                heights[3] += 4
                last = tick
            before = heights.copy()
            for i, h in enumerate(before):
                if h >= 2:
                    heights[i] -= 2
                    if i:
                        heights[i - 1] += 1
                    if i < 6:
                        heights[i + 1] += 1
        history.append((heights.copy(), last))
    return history, fired


def trajectory(root, key):
    return call("inspect", root, "control/" + key)["attempts"][0]["report"]["runs"][0]


def write(doc):
    path.write_text(json.dumps(doc))


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/composition"
    path = base / "project.json"
    doc = json.loads(path.read_text())
    original = call("plan", path)
    for kind in ("controller", "initializer", "intervention", "observer"):
        found = call("discover", *[base / x for x in doc["extensions"]], "--kind", kind)
        assert [f["kind"] for f in found] == [kind]
    root = tmp / "control"
    call("submit", root, path)
    tasks = call("run", root)["tasks"]
    full = trajectory(root, "pile")
    suffix = trajectory(root, "suffix")
    history, fired = reference()
    assert full["series"]["mass"] == [sum(h) for h, _ in history]
    assert full["series"]["unstable"] == [sum(x > 1 for x in h) for h, _ in history]
    assert [e["tick"] for e in full["decisions"] if e["action"] == "feed"] == fired
    assert (
        full["decisions"][5]["scheduled"] == ["pulse"] and full["decisions"][5]["action"] == "feed"
    )
    assert suffix["decisions"] == full["decisions"][12:]
    assert suffix["series"] == {k: v[12:] for k, v in full["series"].items()}
    assert 13 not in fired and history[12][1] == 11 and sum(history[12][0]) < 43
    result = root / "attempts" / tasks["control/pile"]["selected"] / "result"
    for tick in range(0, 25, 6):
        h, last = history[tick]
        checkpoint = json.loads((result / f"{tick}.json").read_text())["body"]
        assert checkpoint["state"] == {"world": h, "memory": last if tick else None}
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM measurements").fetchone() == (76,)
        assert db.execute("SELECT count(*) FROM decisions").fetchone() == (36,)

    assembly = doc["tasks"][0]["plugin"]
    assembly["controller"]["params"]["threshold"] = 10
    write(doc)
    assert call("plan", path)["tasks"][0]["experiment"] != original["tasks"][0]["experiment"]
    assembly["controller"]["params"]["threshold"] = 43
    assembly["schedule"][0]["action"] = "missing"
    write(doc)
    assert "unknown scheduled action" in call("plan", path, code=2)
    assembly["schedule"][0]["action"] = "pulse"
    assembly["interventions"]["pulse"]["params"]["site"] = 7
    write(doc)
    assert "invalid parameters" in call("plan", path, code=2)
    assembly["interventions"]["pulse"]["params"]["site"] = 0
    assembly["initializer"]["state_schema"] = "wrong"
    write(doc)
    assert "schema mismatch" in call("plan", path, code=2)
    del assembly["initializer"]["state_schema"]
    doc["tasks"][1]["step"] = "latest"
    write(doc)
    changed = tmp / "changed"
    call("submit", changed, path)
    module = base / "regulate.py"
    marker = tmp / "injected"
    module.write_text(
        module.read_text()
        + f"""
from pathlib import Path
original = decide
def decide(values,tick,memory,params):
    marker=Path({str(marker)!r})
    if tick==14 and not marker.exists():
        marker.touch()
        return {{"action":"unknown","memory":memory}}
    return original(values,tick,memory,params)
"""
    )
    assert (
        "provider changed"
        in call("run", changed, code=1)["tasks"]["control/pile"]["attempts"][0]["reason"]
    )
    fault = tmp / "fault"
    call("submit", fault, path)
    failure = call("run", fault, code=1)["tasks"]["control/pile"]["attempts"][0]
    assert (
        "undeclared controller action" in failure["reason"] and failure["latest_common_step"] == 12
    )
    assert trajectory(fault, "pile")["series"] is None
    assert trajectory(fault, "suffix")["series"] == suffix["series"]
    assert trajectory(fault, "suffix")["decisions"] == suffix["decisions"]
    with closing(sqlite3.connect(fault / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM decisions").fetchone() == (12,)
        assert db.execute("SELECT count(*) FROM gaps").fetchone() == (1,)
    shutil.rmtree(base)
    (result / "reports/summary.json").unlink()
    call("reindex", root)
    assert trajectory(root, "pile") == full
