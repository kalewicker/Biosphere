"""SUB12 / W12. Installed sorted occurrence reductions and quota recovery."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, "project", *args], capture_output=True, timeout=45, check=False)
    assert p.returncode == code, (args, p.stderr, p.stdout[-500:])
    return json.loads(p.stdout) if code != 2 else p.stderr.decode()


def value(report, index=None):
    state = report["state"]
    if index is None:
        index = state["root"]
    op, *args = state["nodes"][index]
    return [op, *[value(report, i) for i in args]]


def check():
    a, b = ["A"], ["B"]
    f = ["F", a, a]
    g = ["F", a, b]
    sample = call("symbolic", source)
    assert value(sample) == ["Pair", a, g] and sample["normal"]
    assert sample["reductions"] == 1 and sample["trace"][0]["path"] == [0]
    for x, y in product([a, b, f, g], repeat=2):
        report = reduce(dict(doc, initial=["F", x, y]))
        left, right = (a if item == f else item for item in (x, y))
        assert value(report) == (left if left == right else ["F", left, right])
        if x == y:
            assert report["trace"][0]["path"] == []
    forward = {"id": "forward", "left": a, "right": b}
    back = {"id": "back", "left": b, "right": a}
    shared = dict(doc, initial=["Pair", a, a], rules=[forward])
    first = reduce(dict(shared, limits=dict(doc["limits"], reductions=1)))
    assert first["state"] == {"root": 3, "nodes": [["A"], ["Pair", 0, 0], ["B"], ["Pair", 2, 0]]}
    assert value(first) == ["Pair", b, a] and not first["normal"]
    assert reduce(shared, first) == reduce(shared)
    assert [r["path"] for r in reduce(shared)["trace"]] == [[0], [1]]
    loop = dict(doc, initial=a, rules=[forward, back], limits=dict(doc["limits"], reductions=9))
    path = tmp / "loop.json"
    path.write_text(json.dumps(loop))
    result = call("symbolic", path, code=1)
    assert result["reason"] == "reductions" and result["reductions"] == 9 and value(result) == b
    assert result["work"] == 31 and not result["normal"]
    prior = tmp / "saved.json"
    prior.write_text(json.dumps(result))
    more = dict(loop, limits=dict(loop["limits"], reductions=16))
    other = tmp / "larger.json"
    other.write_text(json.dumps(more))
    assert call("symbolic", other, prior, code=1) == reduce(more)
    result["trace"][0]["path"] = [1]
    prior.write_text(json.dumps(result))
    assert "Changed symbolic checkpoint" in call("symbolic", other, prior, code=2)
    prior.write_text("null")
    call("symbolic", other, prior, code=2)
    # The replacement fits, but path copying cannot allocate another parent.
    small = reduce(dict(shared, limits=dict(doc["limits"], nodes=3)))
    assert small["reason"] == "nodes" and small["reductions"] == 0
    assert small["state"]["nodes"] == [["A"], ["Pair", 0, 0]]
    assert small["pending"]["path"] == [0] and reduce(shared, small) == reduce(shared)
    baseline = reduce(shared)
    for n in range(1, baseline["work"]):
        stop = reduce(dict(shared, limits=dict(doc["limits"], work=n)))
        assert stop["reason"] == "work" and stop["work"] == n
        assert reduce(shared, stop) == baseline
    grow = dict(doc, initial=a, rules=[dict(forward, right=["Pair", a, a])])
    for field, n in (("depth", 3), ("occurrences", 5)):
        stop = reduce(dict(grow, limits=dict(doc["limits"], **{field: n})))
        assert stop["reason"] == field and stop["reductions"] == 2
        assert stop["depth"] == 3 and stop["occurrences"] == 5
    for bad in [
        dict(doc, initial=["F", a]),
        dict(doc, initial="$x"),
        dict(doc, rules=[dict(forward, right="$y")]),
        dict(doc, rules=[forward, forward]),
        dict(doc, symbols=dict(doc["symbols"], B=["Other"])),
        dict(doc, limits=dict(doc["limits"], work=True)),
        dict(doc, limits=dict(doc["limits"], depth=2)),
        dict(doc, limits=dict(doc["limits"], nodes=4)),
    ]:
        other.write_text(json.dumps(bad))
        call("symbolic", other, code=2)
    manifest = json.loads((source.parent / "symbolic-project.json").read_bytes())
    manifest["tasks"][0]["input"] = str(source)
    manifest["tasks"].append({"id": "loop", "kind": "symbolic", "input": str(path)})
    root = tmp / "project"
    plan = tmp / "plan.json"
    plan.write_text(json.dumps(manifest))
    estimate = call("plan", plan)["tasks"][0]["symbolic_estimate"]
    assert estimate["initial_occurrences"] == 7 and estimate["initial_nodes"] == 5
    assert estimate["compact_report_bytes_bound"] >= len(json.dumps(sample))
    call("submit", root, plan)
    path.write_text("{}")
    tasks = call("run", root, code=1)["tasks"]
    assert tasks["terms/equal"]["state"] == "completed", tasks
    assert tasks["terms/loop"]["state"] == "stopped", tasks
    call("reindex", root)
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert sorted(db.execute("SELECT unit,state FROM runs")) == [
            ("term", "normal"),
            ("term", "stopped"),
        ]
    out = root / "attempts" / tasks["terms/equal"]["selected"] / "result"
    assert json.loads((out / "report.json").read_bytes()) == sample
    if "--qt" in sys.argv:
        desktop(out.parent, first, shared)
    from runtime.symbolic import publish

    interrupted = tmp / "interrupted"
    interrupted.mkdir()
    (interrupted / "report.pending").write_text("partial")
    publish("resume", interrupted, source)
    assert (interrupted / "report.json").read_bytes() == (out / "report.json").read_bytes()
    publish("verify", interrupted, source)
    (out / "report.json").write_text("{}")
    call("reindex", root, code=2)


def desktop(attempt, first, shared):
    from PySide6 import QtWidgets as W

    from runtime.symbolic_window import Terms

    app = W.QApplication([])
    w = Terms(cli.parent)
    w.resize(980, 560)
    w.show()
    w.load(attempt / "input", attempt / "result/report.json")
    assert "Replay verified" in w.status.text(), w.status.text()
    before, after = w.trees
    assert before.topLevelItem(0).child(0).text(0) == "F"
    assert after.topLevelItem(0).child(0).text(0) == "A"
    path = tmp / "shared.json"
    path.write_text(json.dumps(shared))
    w.load(path)
    assert w.report["trace"][0] == first["trace"][0]
    assert [after.topLevelItem(0).child(i).text(0) for i in (0, 1)] == ["B", "A"]
    w.step.setValue(2)
    assert [after.topLevelItem(0).child(i).text(0) for i in (0, 1)] == ["B", "B"]
    app.processEvents()
    if os.getenv("SUB12_CAPTURE"):
        assert w.grab().save(os.environ["SUB12_CAPTURE"])
    w.load(path, attempt / "result/report.json")
    assert w.report is None and before.topLevelItemCount() == 0
    w.close()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.symbolic.reducer import reduce

    cli = tmp / "bin/biosphere"
    source = share / "examples/symbolic.json"
    doc = json.loads(source.read_bytes())
    check()
