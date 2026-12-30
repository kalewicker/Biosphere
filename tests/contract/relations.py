"""Installed recursive and causal inspector with native and incomplete archives."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Unexpected acceptance")


def call(*args, code=0):
    p = subprocess.run(
        [binary / "biosphere", *map(str, args)], capture_output=True, check=False, timeout=40
    )
    assert p.returncode == code, p.stderr[-512:]
    if args[0] == "project":
        return json.loads(p.stdout)


def check():
    examples = prefix / "share/biosphere/examples"
    out = tmp / "recursive"
    call("recursive", examples / "recursive.json", out, code=1)
    report = r.arena(out)
    assert report["nodes"] == 17
    assert r.gaps({"plan": {"start": 0, "sources": ["digest"]}, "status": "complete"}) == []
    limited = r.Tree(report, 4)
    assert limited.expand((0,)) == [((0, 0), "cycle"), ((0, 1), "node"), ((0, 2), "node")]
    reject(lambda: limited.expand((0, 1)))
    assert len(limited.rows) == 4 and limited.expand((0,)) == []
    tree = r.Tree(report, 128)
    todo = [(0,)]
    while todo:
        todo.extend(p for p, kind in tree.expand(todo.pop()) if kind == "node")
    assert len(tree.paths) == 17 and len(tree.rows) == 26
    assert tree.rows[0, 1, 2] == "shared" and tree.rows[0, 2, 0] == "cycle"
    assert tree.paths[3] != tree.paths[4]
    raw = bytearray((out / "state.bin").read_bytes())
    raw[16 + 17 * 4 + 4] = 1
    (out / "state.bin").write_bytes(raw)
    reject(lambda: r.arena(out))
    report["state_sha256"] = hashlib.sha256(raw).hexdigest()
    (out / "report.json").write_text(json.dumps(report))
    reject(lambda: r.arena(out))
    call("run", examples / "hypergraph.yaml", tmp / "hg")
    h = call("project", "record", tmp / "hg")
    blocked = r.neighborhood(Path(h["path"]), h["head"], 1, 1)
    assert blocked["focus"]["label"] == "blocked_left"
    assert blocked["inputs"][0]["links"] == {"rival": 1}
    winner = r.neighborhood(Path(h["path"]), h["head"], 1, 0)
    assert winner["outputs"][0]["id"] == blocked["focus"]["id"]
    call("run", examples / "gray-scott.yaml", tmp / "field")
    f = call("project", "record", tmp / "field", "--start", 4, "--through", 5)
    view = r.neighborhood(Path(f["path"]), f["head"], 5, 0)
    assert len(view["inputs"]) == 5 and all(
        a["marker"] == "Checkpoint input" for a in view["inputs"]
    )
    assert "Earlier ticks" in view["notes"][0]
    assert any("Outside recorded window" in note for note in view["notes"])
    plan = {"format": segments.FORMAT, "start": 0, "through": 2, "checkpoints": {}}

    def event(key, *parents):
        return {"id": key, "key": [0, "test", 0], "reads": [{"producer": p} for p in parents]}

    layers = [
        {"events": [event("a"), event("b")]},
        {"events": [event("c", "a", "a", "b", "unknown")]},
        {"events": [event("x" * 4096)]},
    ]
    h = segments.persist(trace, plan, enumerate(layers), 2000)
    assert h["last"] == 1 and h["status"] == "truncated"
    v = r.neighborhood(trace, h["head"], 1, 0)
    assert "Truncated" in v["notes"][0]
    assert v["inputs"][0]["links"] == {"read": 2} and v["inputs"][1]["id"] == "b"
    assert v["inputs"][2]["marker"] == "Unresolved input"
    cap = r.neighborhood(trace, h["head"], 1, 0, limit=1)
    assert "2 more inputs" in cap["notes"][-1]
    reject(lambda: r.neighborhood(trace, "stale", 1, 0))
    assert r.gaps({"plan": dict(plan, level="births"), "last": None, "status": "interrupted"}) == [
        "Interrupted · ticks 0–2 unavailable",
        "Births only · dependency links not recorded",
    ]


def desktop():
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from runtime.relations_window import Inspector
    from runtime.studio_window import Home

    app = W.QApplication([])
    home = Home(lib)
    w = Inspector(home)
    w.show()
    tabs = w.findChild(W.QTabWidget)
    tabs.setCurrentWidget(w.spatial)
    app.processEvents()
    assert w.spatial.canvas.isVisible() and w.spatial.scene.shape == (4, 4, 4)
    tabs.setCurrentWidget(w.recursive)
    a = w.recursive
    a.demo()
    app.processEvents()
    assert a.report and a.items[0].childCount() == 3, a.status.text()
    a.items[1].setExpanded(True)
    a.items[2].setExpanded(True)
    a.jump(a.items[1].child(0))
    assert a.tree.currentItem() is a.items[2]
    assert a.items[0].child(0).childCount() == 0
    a.cap.setValue(2)
    assert not a.items[0].isExpanded() and "limit" in a.status.text()
    w.findChild(W.QTabWidget).setCurrentIndex(1)
    e = w.events
    e.demo()
    assert "blocked_left" in e.detail.toPlainText(), e.notice.text()
    app.processEvents()
    winner = next(item for item in e.lanes.scene().items() if item.data(0) == [1, 0])
    point = e.lanes.mapFromScene(winner.sceneBoundingRect().center())
    QTest.mouseDClick(e.lanes.viewport(), Qt.LeftButton, pos=point)
    assert json.loads(e.detail.toPlainText())["focus"]["label"] == "accept"
    e.load(trace)
    app.processEvents()
    assert "Truncated" in e.notice.text()
    assert any(
        "Unresolved" in item.text()
        for item in e.lanes.scene().items()
        if isinstance(item, W.QGraphicsSimpleTextItem)
    )
    if os.getenv("REN07_CAPTURE"):
        assert w.grab().save(os.environ["REN07_CAPTURE"])
    e.load(tmp / "missing.sqlite")
    assert not e.lanes.scene().items() and not e.detail.toPlainText()
    w.close()
    home.close()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    supplied = Path(sys.argv[1]).resolve()
    prefix = supplied.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", prefix],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    binary = prefix / "bin"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import relations as r
    from runtime import segments, studio

    lib = studio.Library(tmp / "library", binary)
    trace = tmp / "truncated.sqlite"
    check()

    if "--qt" in sys.argv:
        desktop()
