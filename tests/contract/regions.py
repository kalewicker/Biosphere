"""Installed UI06–08 timeline, gesture accounting and independent matched Life oracle."""

import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    proc = subprocess.run(
        [binary / "biosphere", *args], capture_output=True, check=False, timeout=45
    )
    assert proc.returncode == code, (args, proc.stderr[-1000:])


def bad(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


def life(cells):
    def count(x, y):
        return sum(
            ((x + dx) % 11, (y + dy) % 9) in cells
            for dx in range(-1, 2)
            for dy in range(-1, 2)
            if dx or dy
        )

    return {
        (x, y)
        for x in range(11)
        for y in range(9)
        if count(x, y) == 3 or ((x, y) in cells and count(x, y) == 2)
    }


def check(folder, expected):
    report = json.loads((folder / "reports/summary.json").read_bytes())
    assert (
        report["comparison"]["sham_matches_control"]
        and report["comparison"]["control_matches_parent"]
    )
    assert report["comparison"]["changed_sites"][0] == len(expected[0] ^ expected[2])
    for index, (row, trace) in enumerate(zip(report["runs"], report["life"], strict=True)):
        assert trace["backend"] == backend
        changed = expected[0] ^ expected[2]
        commands = trace["journal"]["commands"]
        assert {(c["x"], c["y"]) for c in commands} == (changed if index else set())
        assert len(commands) == (len(changed) if index else 0)
        current = expected[index]
        for tick in range(12, 49):
            raw = (folder / row["source"] / "output" / f"{tick}.life").read_bytes()
            assert raw[28:] == bytes((x, y) in current for y in range(9) for x in range(11)), (
                index,
                tick,
            )
            assert trace["counts"][tick - 12] == len(current)
            current = life(current)


def test():
    parent = root / "attempts" / row["attempt"] / "result"

    def fingerprints():
        return {
            p.relative_to(parent): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in parent.rglob("*")
            if p.is_file()
        }

    before = fingerprints()
    bad(lambda: regions.checkpoint(project, row, 4))
    bad(lambda: regions.checkpoint(project, row, 48))
    d = regions.Draft(frame)
    bad(lambda: d.plan(row))
    bad(lambda: d.preview("copy"))
    bad(lambda: d.preview("paint", [(1, 1), (1000000, 0)]))
    bad(lambda: d.preview("paste", [(1, 2)]))
    bad(lambda: d.preview("lasso", [(0, 0)]))
    big = d.preview("paint", [(0, 0)], radius=12)
    assert len(big.mask) == 99
    wall = regions.Draft(read_frame(root, rows["wall"], 12))
    clipped = wall.preview("paint", [(0, 0)], 1)
    assert clipped.clipped == 2 and clipped.mask == {0, 1, 11}
    selection = wall.preview("rectangle", [(0, 0), (1, 1)])
    bad(lambda: selection.preview("move", [(10, 8)]))
    assert not selection.changes and len(selection.events) == 1
    assert selection.preview("copy").preview("paste", [(10, 8)]).clipped == 3
    d = d.preview("paint", [(-1, 0), (2, 0)])
    assert d.mask == {10, 0, 1, 2}
    d = d.preview("erase", [(1, 0)])
    d = d.preview("lasso", [(0, 0), (2, 0), (2, 1), (0, 1)])
    assert d.selection == {0, 1, 2, 11, 12, 13}
    d = d.preview("rectangle", [(3, 1)], add=True)
    assert d.selection == {0, 1, 2, 11, 12, 13, 14}
    d = d.preview("copy").preview("paste", [(6, 6)]).preview("move", [(7, 6)])
    assert regions.Draft.replay(frame, d.events).image().raw == d.image().raw
    plan = d.plan(row)
    source = {(i % 11, i // 11) for i, x in enumerate(frame.raw[28:]) if x}
    assert not source.intersection({(x, y) for x in range(4) for y in range(2)})
    edited = source | {(10, 0), (0, 0), (2, 0), (7, 6), (9, 6)}
    assert {(i % 11, i // 11) for i, x in enumerate(d.image().raw[28:]) if x} == edited
    for key in ("mask_sha256", "writes", "post_sha256", "checkpoint_sha256", "version"):
        invalid = copy.deepcopy(plan)
        if key == "writes":
            invalid["events"][0]["writes"][0][1] ^= 1
        elif key == "mask_sha256":
            invalid["events"][0][key] = "0" * 64
        else:
            invalid[key] = 3 if key == "version" else "0" * 64
        if key in ("writes", "mask_sha256"):
            invalid["events_sha256"] = regions.digest(invalid["events"])
        path = tmp / "invalid.json"
        path.write_text(json.dumps(invalid))
        call("fork", parent, path, tmp / "bad", code=2)
        assert not (tmp / "bad").exists()
    changed = copy.deepcopy(d.events)
    changed[0]["points"][0][1] += 1
    bad(lambda: regions.Draft.replay(frame, changed))
    key = regions.submit(project, row, d)
    head = project.status()["head"]
    assert regions.submit(project, row, d) == key and project.status()["head"] == head
    parent.rename(tmp / "absent")
    blocked = project.status()["tasks"][key]
    assert blocked["state"] == "blocked" and not blocked["attempts"]
    from runtime import queue_view

    waiting = next(r for r in queue_view.snapshot(lib, entry)["rows"] if r["task"] == key)
    assert (
        waiting["state"] == "blocked"
        and waiting["block_reason"] == "parent evidence missing or changed"
    )
    bad(lambda: project.run())
    assert project.status()["head"] == head
    (tmp / "absent").rename(parent)
    assert project.run()["tasks"][key]["state"] == "completed"
    task = project.inspect(key)
    result = root / task["attempts"][0]["path"] / "result"
    assert task["attempts"][0]["report"]["fork"]["plan"] == plan
    expected = [source, source, edited]
    check(result, expected)
    branch = next(r for r in lib.streams(lib.refresh(entry)) if r["task"] == key)
    timeline = Timeline(lib, entry, branch)
    assert timeline.grid_change == 12 and len(timeline.lanes) == 3
    assert {l.row["treatment"] for l in timeline.lanes} == {"sham", "intervention", "control"}
    comparison = Comparison(timeline, 12)
    assert comparison.grid_change == 12 and comparison.fork["plan"] == plan
    assert comparison.difference(comparison.frames(12))[0] == len(source ^ edited)
    prior_head = project.status()["head"]
    undo_parent, undo_draft = comparison.undo(lib, entry)
    assert undo_parent["worker"] == row["worker"] and undo_draft.events == d.events[:-1]
    assert project.status()["head"] == prior_head
    comparison.save(tmp / "fork.json", [12, 13, 14], set())
    saved = json.loads((tmp / "fork.json").read_text())
    assert saved["comparison"]["commands"] == [
        t["journal"]["commands"] for t in task["attempts"][0]["report"]["life"]
    ]
    assert fingerprints() == before
    parent.rename(tmp / "offline")
    from runtime.studio import ERRORS

    try:
        comparison.undo(lib, entry)
    except ERRORS:
        pass
    else:
        raise AssertionError("Undo with missing parent")
    replay = tmp / "replay"
    call("replay", result, replay)
    call("reindex", replay)
    check(replay, expected)
    assert json.loads((replay / "reports/summary.json").read_bytes())["replay_verified"]


def desktop():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from runtime.laboratory import Laboratory
    from runtime.region_window import Editor

    app = QApplication([])
    lab = Laboratory(lib, entry, row)
    lab.show()
    from runtime.timeline_window import TimelineWindow

    dialog = TimelineWindow(lab)
    dialog.show()
    dialogue_tick = dialog.model.count_change
    dialog.seek(dialogue_tick)
    app.processEvents()
    assert dialog.replay.isEnabled() and all(v.frame is None for v in dialog.views)
    dialog.replay.click()
    assert "Replayed" in dialog.status.text(), dialog.status.text()
    assert all(v.frame.tick == 25 for v in dialog.views) and not dialog.open.isEnabled()
    if os.getenv("UI07_CAPTURE"):
        dialog.grab().save(os.environ["UI07_CAPTURE"])
    dialog.seek(26)
    assert all(v.frame is None for v in dialog.views)
    from runtime.comparison_window import CompareWindow

    dialog.seek(24)
    assert dialog.compare.isEnabled()
    from PySide6.QtCore import QTimer

    opened = []

    def close_comparison():
        active = app.activeModalWidget()
        opened.append(isinstance(active, CompareWindow))
        active.accept()

    QTimer.singleShot(10, close_comparison)
    dialog.compare.setFocus()
    QTest.keyClick(dialog.compare, Qt.Key_Space)
    assert opened == [True]
    window = CompareWindow(lab, dialog.model, 24)
    window.show()
    app.processEvents()
    QTest.mouseClick(window.jumps[0], Qt.LeftButton)
    assert window.ticks() == [25] * 3 and all(v.frame is None for v in window.views)
    window.replay.setFocus()
    QTest.keyClick(window.replay, Qt.Key_Space)
    assert "1 changed site" in window.status.text(), window.status.text()
    assert "1 → 0" in window.sites.toPlainText()
    if os.getenv("UI08_CAPTURE"):
        assert window.grab().save(os.environ["UI08_CAPTURE"])
    window.lock_time.click()
    QTest.keyClick(window.clocks[1], Qt.Key_Up)
    assert window.ticks() == [25, 26, 25] and not window.sites.toPlainText()
    window.views[2].magnify(1.25)
    assert all(v.zoom == 1.25 for v in window.views)
    window.lock_view.click()
    window.views[2].magnify(2)
    assert window.views[0].zoom == 1.25 and window.views[2].zoom == 2.5
    window.lock_time.click()
    assert window.ticks() == [25] * 3 and window.views[2].zoom == 2.5
    window.lock_view.click()
    assert window.views[2].zoom == 1.25
    window.jumps[1].click()
    assert window.ticks() == [28] * 3 and all(v.frame.tick == 28 for v in window.views)
    window.close()
    dialog.seek(28)
    dialog.open.click()
    assert lab.target() == 28
    editor = Editor(lab, project, row, frame)
    editor.show()
    app.processEvents()
    canvas = editor.canvas

    def pt(x, y):
        center, scale = canvas.geometry_world()
        return (canvas.origin() + (QPointF(x + 0.5, y + 0.5) - center) * scale).toPoint()

    def gesture(tool, points):
        editor.tools[tool].click()
        QTest.mousePress(canvas, Qt.LeftButton, pos=pt(*points[0]))
        for p in points[1:-1]:
            QTest.mouseMove(canvas, pt(*p))
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=pt(*points[-1]))
        app.processEvents()
        assert editor.pending, editor.note.text()

    gesture("paint", [(2, 2), (4, 3)])
    first = editor.pending.mask
    assert not editor.draft.changes and not editor.queue.isEnabled()
    QTest.keyClick(editor, Qt.Key_Escape)
    assert editor.pending is None
    canvas.magnify(1.2)
    gesture("paint", [(2, 2), (4, 3)])
    assert editor.pending.mask == first
    editor.apply.click()
    canvas.reset()
    gesture("lasso", [(1, 1), (4, 1), (4, 4), (1, 4)])
    editor.apply.click()
    assert len(editor.draft.selection) == 16
    editor.copy.click()
    gesture("paste", [(6, 3)])
    if os.getenv("UI06_CAPTURE"):
        assert editor.grab().save(os.environ["UI06_CAPTURE"])
    editor.apply.click()
    gesture("move", [(7, 4)])
    editor.apply.click()
    editor.undo.click()
    assert editor.draft.events[-1]["tool"] == "paste"
    editor.queue.click()
    assert not editor.isVisible(), editor.note.text()
    assert len(project.status()["tasks"]) == 2
    assert all(t["state"] == "completed" for t in project.run()["tasks"].values())
    branch = next(r for r in lib.streams(lib.refresh(entry)) if r["task"] != row["task"])
    matched = CompareWindow(lab, Timeline(lib, entry, branch), 12)
    matched.show()
    app.processEvents()
    assert matched.undo.isVisible() and matched.model.grid_change == 12
    drafts = []

    def inspect_draft():
        active = app.activeModalWidget()
        drafts.append(active.draft.events)
        active.queue.click()
        if active.isVisible():
            active.accept()

    QTimer.singleShot(10, inspect_draft)
    matched.undo.click()
    assert drafts == [editor.draft.events[:-1]]
    second = project.run()["tasks"]
    assert len(second) == 3 and all(t["state"] == "completed" for t in second.values())
    assert (
        project.inspect(branch["task"])["attempts"][0]["report"]["fork"]["plan"]["events"]
        == editor.draft.events
    )
    sibling = next(key for key in second if key not in (row["task"], branch["task"]))
    assert project.inspect(sibling)["attempts"][0]["report"]["fork"]["plan"]["events"] == drafts[0]
    matched.close()
    lab.close()
    app.processEvents()


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    supplied = Path(sys.argv[1]).resolve()
    prefix = supplied.parents[1]
    if not (prefix / "share/biosphere/project-runtime").is_dir():
        prefix = tmp / "install"
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", prefix],
            stdout=subprocess.DEVNULL,
            check=True,
        )
    binary = prefix / "bin"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import regions
    from runtime.frames import read_frame
    from runtime.studio import Library, queue_example

    backend = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "--qt" else "cpu"
    recipe = tmp / "parent.yaml"
    recipe.write_text(
        (prefix / "share/biosphere/examples/life.yaml")
        .read_text()
        .replace("backend: cpu", "backend: " + backend)
    )
    root = tmp / "project"
    queue_example(binary, root, recipe)
    lib = Library(tmp / "library", binary)
    entry = lib.remember(root)
    project = lib.project(entry)
    assert project.run()["tasks"]["studio/model"]["state"] == "completed"
    rows = {r["treatment"]: r for r in lib.streams(lib.refresh(entry))}
    row = rows["torus"]
    frame = read_frame(root, row, 12)
    from runtime.comparison import Comparison
    from runtime.timeline import Timeline

    timeline = Timeline(lib, entry, row)
    assert (timeline.count_change, timeline.grid_change) == (25, 28)
    assert timeline.nearest(26) == 24 and timeline.nearest(27) == 28
    assert timeline.span(25) == (24, 28) and not timeline.frames(25)
    grids = timeline.frames(25, True)
    assert sorted(sum(f.raw[28:]) for f in grids) == [4, 5]
    assert all("25" not in l.row["frames"] for l in timeline.lanes)
    bad(lambda: timeline.frames(49))
    bad(lambda: Comparison(timeline, 25))
    bad(lambda: Comparison(timeline, 36))
    comparison = Comparison(timeline, 24)
    assert comparison.count_change == 25 and comparison.grid_change == 28
    assert (
        comparison.frames(25) == [] and comparison.difference(comparison.frames(25, True))[0] == 1
    )
    assert (
        comparison.initial[0].raw == comparison.initial[1].raw
        and not comparison.initial[2].periodic
    )
    export = tmp / "compare.json"
    comparison.save(export, [25] * 3, {25})
    saved = json.loads(export.read_text())
    assert regions.digest(saved["comparison"]) == saved["sha256"]
    assert saved["comparison"]["plot"]["rows"][1] == [25, 5, 5, 4]
    assert all(cursor["state"] == "replayed" for cursor in saved["comparison"]["playheads"])
    try:
        comparison.save(export, [24] * 3, set())
    except FileExistsError:
        pass
    else:
        raise AssertionError("Overwrote comparison")
    lane = timeline.lanes[0]
    lane.trace["counts"][26] += 1
    bad(lambda: Comparison(timeline, 24))
    bad(lambda: timeline.frames(25, True))
    lane.trace["counts"][26] -= 1
    lane.row["frames"]["28"] = "0" * 64
    bad(lambda: timeline.frames(25, True))
    (desktop if "--qt" in sys.argv else test)()
