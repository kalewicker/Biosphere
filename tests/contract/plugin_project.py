"""Install, extend and recover a project using only the public project surface."""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, timeout=30, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-600:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def inspect(root, task="pile"):
    return call("inspect", root, "demo/" + task)["attempts"][0]["report"]


def reference():
    # Distribute grains from each unstable site into a fresh array.
    heights = [0, 0, 0, 32, 0, 0, 0]
    history = [heights]
    for _ in range(24):
        nxt = heights.copy()
        for i, n in enumerate(heights):
            if n >= 2:
                nxt[i] -= 2
                if i > 0:
                    nxt[i - 1] += 1
                if i + 1 < len(nxt):
                    nxt[i + 1] += 1
        heights = nxt
        history.append(heights)
    return history


def failures(tmp):
    original = engine.read_text()
    engine.write_text(
        original
        + f"""
import os
from pathlib import Path
step = advance
def advance(state,tick,config):
    marker=Path({str(tmp / "fault")!r})
    if tick==9 and not marker.exists():
        marker.touch()
        os._exit(43)
    return step(state,tick,config)
"""
    )
    root = tmp / "failure"
    doc = json.loads(project.read_text())
    doc["tasks"][1]["step"] = "latest"
    fault = project.with_name("failure.json")
    fault.write_text(json.dumps(doc))
    call("submit", root, fault)
    tasks = call("run", root, code=1)["tasks"]
    a = tasks["demo/pile"]["attempts"][0]
    assert a["state"] == "failed" and "exit 43" in a["reason"] and a["latest_common_step"] == 6
    failed = inspect(root)
    assert failed["runs"][0]["samples"] is None and not failed["attempts"][0]["selected"]
    recovered = inspect(root, "suffix")
    assert recovered["restore"]["step"] == 6 and recovered["runs"][0]["samples"] == samples[6:]
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM gaps").fetchone() == (1,)
        assert db.execute("SELECT sum(selected) FROM run_attempts").fetchone() == (1,)
    assert inspect(root) == failed
    engine.write_text(original)


def interrupt(tmp):
    original = engine.read_text()
    marker = tmp / "entered"
    engine.write_text(
        original
        + f"""
import time
from pathlib import Path
step = advance
def advance(state,tick,config):
    marker=Path({str(marker)!r})
    if tick==7 and not marker.exists():
        marker.touch()
        time.sleep(0.6)
    return step(state,tick,config)
"""
    )
    root = tmp / "interrupt"
    call("submit", root, project)
    with subprocess.Popen([cli, "project", "run", root], stdout=subprocess.DEVNULL) as proc:
        deadline = time.monotonic() + 15
        while not marker.exists():
            assert proc.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        proc.kill()
        proc.wait()
    boundary = next(root.glob("attempts/*/result/6.json"))
    stamp = boundary.stat().st_mtime_ns
    while True:
        p = subprocess.run(
            [cli, "project", "resume", root], capture_output=True, timeout=20, check=False
        )
        if p.returncode == 0:
            break
        assert b"active" in p.stderr and time.monotonic() < deadline, p.stderr
        time.sleep(0.05)
    assert boundary.stat().st_mtime_ns == stamp
    assert inspect(root)["runs"][0]["samples"] == samples
    assert json.loads(p.stdout)["tasks"]["demo/pile"]["attempts"][0]["recoveries"] == 1
    engine.write_text(original)


def mixed(tmp):
    # Supply an independently defined engine and schema after installation.
    module = external / "counter.py"
    module.write_text("""
def validate(config):
    return config == {}
def initial(config):
    return {"n": 0}
def advance(state, tick, config):
    return {"n": state["n"] + tick}
def observe(state):
    return state["n"]
""")
    spec = json.loads((external / "manifest.json").read_text())
    spec.update(module=module.name, id="counter", state_schema="counter.v1", metric="sum")
    (external / "counter.json").write_text(json.dumps(spec))
    (external / "steps.json").write_text('{"config":{}, "stop":7, "checkpoint_every":3}')
    doc = json.loads(project.read_text())
    doc["limits"].update(slots=2, host_mib=768)
    doc["tasks"] = [
        {"id": "counter", "kind": "study", "plugin": "counter.json", "recipe": "steps.json"},
        {
            "id": "life",
            "kind": "study",
            "recipe": str(prefix / "share/biosphere/examples/life.yaml"),
        },
        {"id": "tail", "kind": "restore", "source": "counter", "step": 3},
    ]
    manifest = external / "mixed.json"
    manifest.write_text(json.dumps(doc))
    root = tmp / "mixed"
    call("submit", root, manifest)
    assert call("run", root)["tasks"]["demo/life"]["state"] == "completed"
    assert inspect(root, "counter")["runs"][0]["samples"] == [0, 1, 3, 6, 10, 15, 21, 28]
    assert inspect(root, "tail")["runs"][0]["samples"] == [6, 10, 15, 21, 28]
    doc["tasks"] = doc["tasks"][:1]
    manifest.write_text(json.dumps(doc))
    module.write_text(module.read_text().replace('return state["n"]', "return False"))
    bad = tmp / "bad"
    call("submit", bad, manifest)
    assert (
        "signed 64-bit"
        in call("run", bad, code=1)["tasks"]["demo/counter"]["attempts"][0]["reason"]
    )
    assert not inspect(bad, "counter")["checkpoints"]


with TemporaryDirectory() as work:
    tmp = Path(work)
    prefix = tmp / "installed"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    external = tmp / "external"
    shutil.copytree(prefix / "share/biosphere/sdk-templates/sandpile", external)
    project = external / "project.json"
    engine = external / "engine.py"
    history = reference()
    samples = list(map(sum, history))
    root = tmp / "control"
    plan = call("plan", project)
    assert plan["tasks"][0]["plugin"]["id"] == "example.sandpile"
    call("submit", root, project)
    rows = call("run", root)["tasks"]
    assert inspect(root)["runs"][0]["samples"] == samples
    assert inspect(root, "suffix")["runs"][0]["samples"] == samples[12:]
    out = root / "attempts" / rows["demo/pile"]["selected"] / "result"
    for tick in range(0, 25, 6):
        assert json.loads((out / f"{tick}.json").read_text())["body"]["state"] == history[tick]
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM checkpoints").fetchone() == (8,)
    mixed(tmp)
    failures(tmp)
    interrupt(tmp)
    descriptor = external / "manifest.json"
    original = descriptor.read_text()
    for field, value in (("backend", "cuda"), ("api", "future"), ("capabilities", [])):
        descriptor.write_text(json.dumps(dict(json.loads(original), **{field: value})))
        call("plan", project, code=2)
    descriptor.write_text(original)
    changed = tmp / "changed"
    call("submit", changed, project)
    engine.write_text(engine.read_text() + "\n# revision\n")
    assert call("plan", project)["tasks"][0]["experiment"] != plan["tasks"][0]["experiment"]
    assert (
        "implementation changed"
        in call("run", changed, code=1)["tasks"]["demo/pile"]["attempts"][0]["reason"]
    )
    shutil.rmtree(external)
    (out / "reports/summary.json").unlink()
    (root / "catalog.sqlite").unlink()
    call("reindex", root)
    assert inspect(root)["runs"][0]["samples"] == samples
    (out / "6.json").write_text("{}")
    assert "changed evidence" in call("reindex", root, code=2)
