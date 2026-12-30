"""Exercise installed Studio across two client lifetimes and a single worker."""

import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def wait_for(fn):
    until = time.monotonic() + 12
    while time.monotonic() < until:
        result = fn()
        if result:
            return result
        time.sleep(0.03)
    raise AssertionError(fn)


def client(tmp, reopen):
    from runtime.studio import Library, observe

    lib = Library(tmp / "library", tmp / "bin")
    project = tmp / "project"
    if "--qt" in sys.argv:
        from runtime.studio_window import Home, W

        app = W.QApplication([])
        w = Home(lib, None if reopen else project)
        w.show()

        def update():
            app.processEvents()
            return w.cards

        wait_for(update)
        if reopen:
            assert not w.rows and w.attach_button.isEnabled()
            assert "Tick 4 / 4" in w.running.item(0).text()
            w.attach_button.click()
        wait_for(lambda: update() and w.rows)
        app.processEvents()
        row = w.rows[w.stream.currentIndex()]
        assert "available to schedule" in w.budget.text() and "used of" in w.space.text()
        if reopen:
            assert "First unseen   ·   Sample 2   ·   Tick 3   ·   Value 5" in w.catchup.text()
            assert "Tick 4 / 4" in w.catchup.text()
            if os.getenv("BIOSPHERE_STUDIO_CAPTURE"):
                assert w.grab().save(os.environ["BIOSPHERE_STUDIO_CAPTURE"])
        w.lab_button.click()
        (lab,) = w.labs
        assert lab.table.rowCount() == len(row["points"]) and "external" in lab.metadata.text()
        w.close()
        assert lab.isVisible()
        lab.close()
    else:
        if not reopen:
            lib.remember(project)
        uid = lib.recents()[0]["id"]
        cards, rows = observe(lib, uid)
        assert cards[0]["view"]["storage"]["budget_bytes"] == 512 * 1024**2
        (row,) = rows
        lib.acknowledge(row)
    print(json.dumps(row))


def launch_example(tmp):
    from unittest.mock import patch

    from runtime.studio import Library
    from runtime.studio_window import Home, W

    app = W.QApplication([])
    w = Home(Library(tmp / "library", tmp / "bin"))
    w.show()
    w.destination = lambda title: tmp / "life"
    from runtime.studio_window import Gallery

    dialog = Gallery(w)
    dialog.show()
    for index in range(7):
        dialog.list.setCurrentRow(index)
        app.processEvents()
        assert dialog.question.text() == dialog.items[index]["question"]
        assert dialog.lines["expected"].text() and dialog.pattern.isVisible()
    dialog.list.setCurrentRow(0)
    app.processEvents()
    if os.getenv("BIOSPHERE_GALLERY_CAPTURE"):
        assert dialog.grab().save(os.environ["BIOSPHERE_GALLERY_CAPTURE"])
    dialog.create_button.click()
    assert not dialog.isVisible()

    def queued():
        app.processEvents()
        return w.current()

    entry = wait_for(queued)
    assert entry["view"]["jobs"][0]["state"] == "queued"
    with patch.object(W.QMessageBox, "question", return_value=W.QMessageBox.Yes):
        w.action(entry, "Run queued tasks")
    w.close()


def verify_frames(root, rows):
    from runtime.frames import decode, frame_path, read_frame
    from runtime.picking import graph_table, grid_stack, mask_tile

    for row in rows:
        frames = [read_frame(root, row, int(t)) for t in sorted(row["frames"], key=int)]
        first = frames[0]
        assert first.tick == 0 and frames[-1].tick == row["points"][-1]["tick"]
        if first.profile == "life":
            assert len(frames) == 13 and first.pick(1, 0) == (1, 0, (1,))
            if first.periodic:
                assert first.pick(-0.1, 9.2) == first.pick(10, 0)
                assert grid_stack(first, -0.1, 9.2, 0, True) == grid_stack(first, 10, 0, 0, True)
                assert not grid_stack(first, -1.1, 0, 0, True)
            else:
                assert first.pick(-0.1, 9.2) is None
                assert not grid_stack(first, first.width, 0, 0, True)
        elif first.profile == "field":
            assert len(frames) == 17 and first.pick(4, 3) == (4, 3, (0.5, 0.25))
            assert first.pick(9.25, -0.2) == first.pick(0, 6)
            assert mask_tile(first, 4, 3, 1, 1, 0) == bytes([1])
            assert mask_tile(first, 4, 3, 1, 1, 1) == bytes([0])
            raw = bytearray(first.raw)
            struct.pack_into("<6f", raw, 36, 0.49999, 0, 0.5, 0, 0.50001, 0)
            near = decode("field", bytes(raw), 0, 1)
            assert mask_tile(near, 0, 0, 3, 1, 0) == bytes([0, 1, 1])
            assert near.tile(1, 0, 1, 1, 0) == near.tile(2, 0, 1, 1, 0)
            assert near.inspect("1 0") != near.inspect("2 0")
            assert near.pick(1, 0)[2] != near.pick(2, 0)[2]
            assert grid_stack(near, 1, 0, 0, True) != grid_stack(near, 2, 0, 0, True)
            assert grid_stack(first, 4, 3, 0, True)[0].parent == 1 + 3 * first.width + 4
        else:
            assert len(frames) == 2 and first.edges[0] == (10, 0, 1, 2)
            table = graph_table(first, 0, True)
            assert sorted(h.draw for h in table.values()) == list(range(1, len(table) + 1))
            assert table[10, 1].parent == table["edge", 10].draw
        path = frame_path(root, row, 0)
        bad = {**row, "frames": {"0": "0" * 64}}
        try:
            read_frame(root, bad, 0)
        except ValueError as error:
            assert "digest" in str(error)
        else:
            raise AssertionError("accepted changed frame")
        assert path.read_bytes() == first.raw
    # Tile boundary and odd last column.
    raw = struct.pack("<8sIIIQ", b"BSLIFE01", 259, 3, 1, 0) + bytes(i % 2 for i in range(259 * 3))
    wide = decode("life", raw, 0, 1)
    assert wide.tile(256, 0, 3, 3, 0) == bytes([0, 1, 0, 1, 0, 1, 0, 1, 0])


def layer_checks(app, lab, screen):
    from threading import Event
    from unittest.mock import patch

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    from runtime import viewport

    canvas = lab.canvas
    frame, source = canvas.frame, canvas.source

    def pick(pos):
        app.processEvents()
        canvas.grab()
        QTest.mouseClick(canvas, Qt.RightButton, pos=pos)
        assert canvas.ticket
        wait_for(lambda: app.processEvents() is None and canvas.ticket is None)
        assert lab.depth.count() == len(canvas.stack)
        return canvas.stack

    lab.mask.click()
    if frame.profile == "hypergraph":

        def project(p):
            return screen(p.x(), p.y())

        canvas.grab()
        pin = canvas.links[1, 2].currentPosition()
        assert pick(project(pin))[0].pin == 2
        hits = pick(project(canvas.positions["node", 8]))
        assert hits[0].parent == hits[1].draw and hits[1].key == ("node", 8)
        canvas.positions["node", 9] = QPointF(canvas.positions["node", 8])
        hits = pick(project(canvas.positions["node", 8]))
        bottom = next(i for i, h in enumerate(hits) if h.key == ("node", 8) and not h.parent)
        assert hits[0].key == ("node", 9)
        lab.depth.setCurrentIndex(bottom)
        lab.depth.activated.emit(bottom)
        assert canvas.selection == ("node", 8)
        canvas.reset()
        lab.mode.setCurrentIndex(1)
        canvas.grab()
        for eid in (1, 2, 3):
            path = canvas.links[eid, 0]
            hits = pick(project(path.pointAtPercent(0.5)))
            assert any(h.key == ("edge", eid) for h in hits)
        lab.mode.setCurrentIndex(0)
    else:
        x, y = (1, 0) if frame.profile == "life" else (4, 3)
        if frame.profile == "field":
            lab.mode.setCurrentIndex(0)
        app.processEvents()
        center = screen(x + 0.5, y + 0.5)
        canvas.magnify(1.4, QPointF(center))
        hits = pick(center)
        assert len(hits) == 2 and hits[0].parent == hits[1].draw and hits[0].key == (x, y)
        assert canvas.image(0, 0, True).pixelIndex(x, y) == 1
        canvas.reset()
        lab.resize(lab.width() + 115, lab.height() + 51)
        app.processEvents()
        start = screen(3, 3)
        QTest.mousePress(canvas, Qt.LeftButton, pos=start)
        QTest.mouseMove(canvas, start + QPointF(23, 12).toPoint())
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=start + QPointF(23, 12).toPoint())
        assert canvas.pan != QPointF()
        assert pick(screen(x + 0.5, y + 0.5)) == hits
        if frame.periodic:
            assert pick(screen(-0.5, 0.5)) == pick(screen(frame.width - 0.5, 0.5))
        else:
            assert not pick(screen(-0.5, 0.5))
        canvas.reset()

        # Even a running job that cannot be cancelled must lose ownership.
        original = viewport.depth
        for alter in (
            lambda: canvas.display(frame, ("other",)),
            lambda: canvas.display(frame, source),
            lambda: canvas.magnify(1.1),
            lambda: lab.mask.click(),
            lambda: lab.resize(lab.width() + 10, lab.height()),
        ):
            started, release = Event(), Event()

            def delayed(*args, started=started, release=release):
                started.set()
                assert release.wait(4)
                return original(*args)

            canvas.display(frame, source)
            canvas.selection = None
            canvas.grab()
            with patch.object(viewport, "depth", delayed):
                canvas.request_pick(QPointF(screen(x + 0.5, y + 0.5)))
                future = canvas.ticket[1]
                try:
                    assert started.wait(2)
                    alter()
                finally:
                    release.set()
                assert future.result(timeout=2)
                canvas.finish_pick()
                assert not canvas.stack and canvas.selection is None
        canvas.reset()
        canvas.grab()
        # A newer pick supersedes an unconsumed result in the same generation.
        canvas.request_pick(QPointF(screen(x + 0.5, y + 0.5)))
        canvas.ticket[1].result(timeout=2)
        canvas.request_pick(QPointF(screen(0.5, 0.5)))
        canvas.ticket[1].result(timeout=2)
        canvas.finish_pick()
        assert canvas.selection == (0, 0)
        lab.mask.setChecked(True)
        canvas.display(frame, source)
        assert pick(screen(x + 0.5, y + 0.5)) == hits
    assert canvas.frame.raw == frame.raw


def capture_check(lab):
    from hashlib import sha256
    from unittest.mock import patch

    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog

    from runtime.capture import Capture, ExportDialog, timeline

    assert lab.capture.isEnabled()
    dialog = ExportDialog(lab)
    shot = dialog.capture
    assert timeline([1, 3, 10], 50)[2] == {"tick": 10, "timestamp_ms": 450, "gap_before": [4, 10]}
    with TemporaryDirectory() as folder:
        path = Path(folder)
        a, b = lab.ticks[:2]
        assert shot.export(path / "cancel", a, b, 125, lambda i: i == 1) is None
        assert (path / "cancel.partial/000000.png").exists() and not (path / "cancel").exists()
        single = path / "image"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(single), "")):
            dialog.save()
        assert "Saved" in dialog.info.text(), dialog.info.text()
        assert len(list(single.glob("*.png"))) == 1
        try:
            shot.export(single, a, b, 125)
        except ValueError:
            pass
        else:
            raise AssertionError("Overwrote existing capture")
        clip = shot.export(path / "clip", a, b, 125)
        data = json.loads((clip / "capture.json").read_bytes())
        assert (
            data["source"]["worker"] == lab.row["worker"]
            and data["view"]["zoom"] == lab.canvas.zoom
        )
        assert [f["timestamp_ms"] for f in data["frames"]] == [0, (b - a) * 125]
        for f in data["frames"]:
            image = clip / f["file"]
            assert sha256(image.read_bytes()).hexdigest() == f["sha256"]
            assert f["source_sha256"] == lab.row["frames"][str(f["tick"])]
            assert not QImage(str(image)).isNull()
        assert (single / "000000.png").read_bytes() == (clip / "000000.png").read_bytes()
        broken = Capture(lab)
        broken.row["frames"][str(b)] = "0" * 64
        try:
            broken.export(path / "bad", a, b, 125)
        except ValueError:
            assert not (path / "bad").exists()
        else:
            raise AssertionError("Corrupt source accepted")


def laboratory(app, lib, root):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    from runtime.frames import decode, frame_path
    from runtime.studio_window import Home

    w = Home(lib, root)
    w.show()

    def process():
        app.processEvents()
        return w.rows

    wait_for(process)
    for i, row in enumerate(w.rows):
        w.stream.setCurrentIndex(i)
        w.lab_button.click()
        lab = next(view for view in w.labs if view.isVisible())
        assert lab.row["stream"] == row["stream"]
        wait_for(lambda lab=lab, row=row: process() and lab.loaded == row["points"][-1]["tick"])
        lab.slider.setValue(0)
        wait_for(lambda lab=lab: process() and lab.loaded == 0)
        canvas = lab.canvas
        frame = canvas.frame
        lab.activateWindow()
        app.processEvents()
        QTest.keyClick(lab, Qt.Key_F11)
        app.processEvents()
        observation = canvas.window()
        assert observation != lab and canvas.frame is frame
        QTest.keyClick(observation, Qt.Key_Escape)
        app.processEvents()
        assert canvas.window() == lab and canvas.frame is frame

        def screen(x, y, canvas=canvas):
            center, scale = canvas.geometry_world()
            return (canvas.origin() + (QPointF(x, y) - center) * scale).toPoint()

        if frame.profile == "hypergraph":
            before = frame_path(root, row, 0).read_bytes()
            key = ("edge", 10)
            a = canvas.positions[key]
            start = screen(a.x(), a.y())
            end = start + QPointF(25, -10).toPoint()
            QTest.mousePress(canvas, Qt.LeftButton, pos=start)
            QTest.mouseMove(canvas, end)
            QTest.mouseRelease(canvas, Qt.LeftButton, pos=end)
            assert canvas.selection == key and "0, 1, 2" in lab.info.text()
            assert screen(canvas.positions[key].x(), canvas.positions[key].y()) == end
            canvas.reset()
            assert frame_path(root, row, 0).read_bytes() == before
        else:
            cell = (4, 3) if frame.profile == "field" else (1, 0)
            anchor = screen(cell[0] + 0.5, cell[1] + 0.5)
            canvas.magnify(2.75, QPointF(anchor))
            QTest.mouseClick(canvas, Qt.LeftButton, pos=anchor)
            assert canvas.selection == cell
            if frame.profile == "field":
                assert "U 0.5" in lab.info.text() and "V 0.25" in lab.info.text()
                assert (
                    lab.mode.currentText().startswith("V")
                    and canvas.image(0, 0).pixelIndex(4, 3) == 64
                )
                lab.mode.setCurrentIndex(0)
                assert "U 0.5" in lab.info.text() and canvas.image(0, 0).pixelIndex(4, 3) == 128
                lab.mode.setCurrentIndex(1)
            canvas.reset()
            if frame.periodic:
                anchor = screen(-0.5, frame.height + 0.5)
                canvas.magnify(1.5, QPointF(anchor))
                QTest.mouseClick(canvas, Qt.LeftButton, pos=anchor)
                assert canvas.selection == (frame.width - 1, 0)
                canvas.reset()
            layer_checks(app, lab, screen)
        assert not lab.grab().isNull()
        if os.getenv("BIOSPHERE_LAB_CAPTURE"):
            assert lab.grab().save(
                str(Path(os.environ["BIOSPHERE_LAB_CAPTURE"]) / (root.name + str(i) + ".png"))
            )
        if frame.profile == "hypergraph":
            edges = [(1, 8, 8, 9), (2, 8, 7, 9), (3, 9, 8, 9)]
            raw = struct.pack("<8s5I", b"BSHGRF01", 0, 0, 4, 0, len(edges)) + b"".join(
                struct.pack("<4I", *e) for e in edges
            )
            canvas.display(decode("hypergraph", raw, 0, 17))
            assert len(canvas.positions) == 6 and not canvas.grab().isNull()
            assert len(canvas.links) == 9
            assert canvas.links[1, 1].currentPosition() != canvas.links[1, 2].currentPosition()
            layer_checks(app, lab, screen)
            lab.mode.setCurrentIndex(1)
            assert not canvas.grab().isNull() and canvas.frame.raw == raw
            assert len(canvas.links) == 3
            assert canvas.links[1, 0].pointAtPercent(0.5) != canvas.links[2, 0].pointAtPercent(0.5)
            assert canvas.links[3, 0].length() > 40
            assert canvas.links[1, 0].pointAtPercent(0) == canvas.positions["node", 8]
            assert canvas.links[1, 0].currentPosition() == canvas.positions["node", 9]
        capture_check(lab)
        lab.play.click()
        wait_for(lambda lab=lab: process() and lab.loaded != 0)
        lab.close()
        app.processEvents()
    w.close()
    app.processEvents()


def exercise(tmp):
    from runtime.studio import Library, observe, queue_example, snapshot

    binary = tmp / "bin"
    cli = binary / "biosphere"
    assert b"--library" in subprocess.check_output([cli, "studio", "--help"])
    lib = Library(tmp / "library", binary)
    project = tmp / "project"
    study = tmp / "worker.yaml"
    study.write_text(
        (ROOT / "examples/live/walk.yaml")
        .read_text()
        .replace("steps: 20", "fault: reconnect")
        .replace("wall_seconds: 15", "wall_seconds: 50")
    )
    queue_example(binary, project, study, ROOT / "tests/fixtures/live_worker.py")
    run = [cli, "project", "run"]
    worker = subprocess.Popen([*run, project], stdout=subprocess.DEVNULL)

    def read_client(phase):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-I", "-B", __file__, tmp, phase, *sys.argv[2:]], timeout=20
            )
        )

    def published(n):
        assert worker.poll() is None
        rows = lib.streams(snapshot(project))
        return rows and len(rows[0]["points"]) == n

    try:
        out = wait_for(
            lambda: next(project.glob("attempts/*/result/runs/*/attempts/1/output"), None)
        )
        wait_for(lambda: published(1))
        before = snapshot(project)
        first = read_client("open")
        assert first["seen"] == 0 and len(first["points"]) == 1
        (out / "second").touch()
        wait_for(lambda: published(3))
        with closing(sqlite3.connect(project / "journal.sqlite")) as db:
            db.execute("BEGIN IMMEDIATE")
            cards, rows = observe(lib, None)
            assert not rows and cards[0]["view"]["jobs"][0]["latest"]["tick"] == 4
            second = read_client("reopen")
        assert first["stream"] == second["stream"] and not second["sealed"]
        assert second["seen"] == 1 and second["points"][1]["tick"] == 3
        lib.acknowledge(first)
        assert lib.streams(snapshot(project))[0]["seen"] == 3
        try:
            lib.acknowledge({**second, "points": list(reversed(second["points"]))})
        except ValueError as e:
            assert "prefix" in str(e)
        else:
            raise AssertionError("rewritten history")
        wait_for(lambda: snapshot(project)["heartbeat"] > before["heartbeat"])
        assert worker.poll() is None and snapshot(project)["head"] == before["head"]
    finally:
        for path in project.glob("attempts/*/result/runs/*/attempts/1/output"):
            (path / "second").touch()
            (path / "release").touch()
        worker.wait(timeout=15)
    assert worker.returncode == 0 and lib.streams(snapshot(project))[0]["sealed"]
    (entry,) = lib.recents()
    lib.note(entry["id"], "local")
    copy = tmp / "copy"
    shutil.copytree(project, copy)
    try:
        lib.remember(copy)
    except ValueError as e:
        assert "collision" in str(e)
    else:
        raise AssertionError("aliased project")
    moved = project.rename(tmp / "moved")
    lib.remember(moved, entry["id"])
    (entry,) = lib.recents()
    assert entry["note"] == "local"
    p = lib.project(entry)
    p.duplicate(tmp / "duplicate")
    assert lib.remember(tmp / "duplicate")["id"] != entry["id"]
    assert lib.archive_counts(entry)[0] == 1
    p.archive()
    assert lib.refresh(entry)["archived"]
    p.archive(False)
    if "--qt" in sys.argv:
        from runtime.studio_window import W

        app = W.QApplication([])
    for name, count in (("life", 49), ("gray-scott", 17), ("hypergraph", 2)):
        dest = tmp / name
        if name == "life" and "--qt" in sys.argv:
            subprocess.run(
                [sys.executable, "-I", "-B", __file__, tmp, "launch"], check=True, timeout=20
            )
            wait_for(
                lambda dest=dest: (
                    (dest / "catalog.sqlite").exists()
                    and snapshot(dest)["jobs"][0]["state"] == "completed"
                )
            )
        else:
            queue_example(binary, dest, tmp / "share/biosphere/examples" / (name + ".yaml"))
            subprocess.run([*run, dest], check=True, stdout=subprocess.DEVNULL, timeout=20)
        rows = lib.streams(lib.remember(dest))
        assert rows and all(r["sealed"] and len(r["points"]) == count for r in rows), (
            name,
            [len(r["points"]) for r in rows],
        )
        verify_frames(dest, rows)
        if "--qt" in sys.argv:
            laboratory(app, lib, dest)


if sys.argv[2:3] in (["open"], ["reopen"], ["launch"]):
    folder = Path(sys.argv[1])
    sys.path.insert(0, str(folder / "share/biosphere/project-runtime"))
    if sys.argv[2] == "launch":
        launch_example(folder)
    else:
        client(folder, sys.argv[2] == "reopen")
else:
    with TemporaryDirectory() as prefix:
        binary = Path(sys.argv[1]).resolve().parent
        if (binary.parent / "share/biosphere/project-runtime").is_dir():
            for name in ("bin", "share", "libexec"):
                shutil.copytree(binary.parent / name, Path(prefix) / name)
        else:
            subprocess.run(
                ["cmake", "--install", binary, "--prefix", prefix],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        sys.path.insert(0, str(Path(prefix) / "share/biosphere/project-runtime"))
        exercise(Path(prefix))
