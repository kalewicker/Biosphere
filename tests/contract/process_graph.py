"""Installed typed canvas, headless parity, delayed feedback and exact restore."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def call(*args, fail=False):
    p = subprocess.run(
        [binary / "biosphere", "project", *args], capture_output=True, timeout=45, check=False
    )
    if fail:
        assert p.returncode == 2, p.stdout
        return p.stderr.decode()
    assert p.returncode == 0, (p.stderr, p.stdout[-600:])
    return json.loads(p.stdout)


def desktop():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from runtime.builder_window import Builder
    from runtime.studio import Library
    from runtime.studio_window import Home, W

    app = W.QApplication([])
    home = Home(Library(tmp / "library", binary))
    w = Builder(home, Draft(binary, source, True))
    g = w.graph
    w.tabs.setCurrentWidget(g)
    w.show()
    app.processEvents()
    assert len(g.canvas.points) == len(g.ports) and w.submit.isEnabled()
    if os.getenv("GRAPH_CAPTURE"):
        assert w.grab().save(os.environ["GRAPH_CAPTURE"])
    g.target.setCurrentText("field/west")
    g.lag.setCurrentIndex(0)
    assert "cycle" in g.info.text()
    g.connect.click()
    assert not w.submit.isEnabled() and "stale" in w.summary.text()
    g.lag.setCurrentIndex(1)
    g.connect.click()
    assert w.submit.isEnabled()
    g.target.setCurrentText("west/enabled")
    g.source.setCurrentText("field/depleted")
    g.connect.click()
    assert not w.submit.isEnabled() and "unit mismatch" in g.info.text()
    w.undo.click()
    g.remove.click()
    assert not w.submit.isEnabled()
    app.processEvents()
    a, b = (g.canvas.points[k].toPoint() for k in ("field/wet", "west/enabled"))
    QTest.mousePress(g.canvas, Qt.LeftButton, pos=a)
    QTest.mouseMove(g.canvas, b)
    QTest.mouseRelease(g.canvas, Qt.LeftButton, pos=b)
    assert w.submit.isEnabled() and w.draft.document["links"]["west/enabled"] == "field/wet"
    w.tabs.setCurrentIndex(2)
    w.source.setPlainText("{")
    assert not w.tabs.isTabEnabled(w.tabs.indexOf(g))
    w.parse.click()
    assert not w.submit.isEnabled() and not w.tabs.isTabEnabled(w.tabs.indexOf(g))
    w.accept()
    home.close()


os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "installed"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    binary = prefix / "bin"
    share = prefix / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from runtime.builder import Draft
    from runtime.environment import verify_interval

    base = share / "sdk-templates/environment"
    recipe = base / "field-recipe.json"
    source = recipe.read_text()
    if "--qt" in sys.argv:
        desktop()
    else:
        d = Draft(binary, source, True)
        assert not d.issues, d.issues
        plugin = call("plan", base / "field-project.json")["tasks"][0]["plugin"]
        assert plugin["settlement"][0] == "field"
        for dst, src, lag, reason in [
            ("field/west", "west/hungry", 0, "cycle"),
            ("west/enabled", "field/depleted", 1, "unit mismatch"),
            ("west/inlet", "field/right", 0, "one tick"),
        ]:
            d.wire(d.revision, dst, src, lag)
            assert reason in d.issues[0][1], d.issues
            reject(d.queue, d.revision, tmp / "blocked")
            recipe.write_text(d.source)
            assert reason in call("plan", base / "field-project.json", fail=True)
            reject(d.wire, d.revision - 1, dst, src, 1)
            d.undo()
            assert d.source == source and not d.issues
        recipe.write_text(source)
        links = dict(d.document["links"])
        for dst in links:
            d.wire(d.revision, dst, None)
        assert d.issues
        for dst, src in links.items():
            d.wire(d.revision, dst, src, 0 if dst.endswith("enabled") else 1)
        assert not d.issues and d.document == json.loads(source)
        root = tmp / "queued"
        d.queue(d.revision, root)
        d.wire(d.revision, "west/enabled", "field/wet", 1)
        task = call("run", root)["tasks"]["watershed/loop"]

        def trajectory(key):
            return call("inspect", root, "watershed/" + key)["attempts"][0]["report"]["runs"][0]

        full = trajectory("loop")
        assert full["exchanges"][5:] == trajectory("suffix")["exchanges"]
        first = full["exchanges"][0]
        assert full["initial_ports"]["field/wet"] is True
        assert first["settled_ports"]["field/wet"] is first["signals"]["west/enabled"] is False
        assert full["inventory"] == {"start": {"water": "16"}, "end": {"water": "16"}}
        out = root / "attempts" / task["selected"] / "result"

        def body(t):
            return json.loads((out / f"{t}.json").read_bytes())["body"]

        reply = body(5)
        verify_interval(plugin, reply, 0, 5, body(0))
        reply["exchanges"][0]["signals"]["west/enabled"] = True
        reject(verify_interval, plugin, reply, 0, 5, body(0))
        root = tmp / "delayed"
        d.queue(d.revision, root)
        call("run", root)
        other = trajectory("loop")["exchanges"][0]
        assert (
            other["signals"]["west/enabled"] is True and other["signals"]["east/enabled"] is False
        )
