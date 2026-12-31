"""REN08 installed projection, original IDs, clip geometry and read-only rotation."""

import json
import math
import os
import subprocess
import sys
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Invalid scene accepted")


def volumes():
    doc = json.loads((examples / "volume.json").read_bytes())
    cube = spatial.Volume(doc)
    assert cube.bounds == ((-2, -2, -2), (2, 2, 2))
    for yaw, pitch in [(32, 34), (-130, -22), (80, 79)]:
        cam = spatial.Camera(cube.bounds, 821, 519, yaw, pitch)
        for xyz in product(range(4), repeat=3):
            world = tuple(i - 1.5 for i in xyz)
            screen = cam.project(world)
            for axis in range(3):
                hit = cube.pick(cam, *screen, axis, xyz[axis])
                assert hit["ijk"] == xyz and hit["center"] == world
                assert hit["depth"] == world[axis]
                assert hit["id"] == hit["value"] == xyz[0] + 4 * xyz[1] + 16 * xyz[2]
    cam = spatial.Camera(cube.bounds, 484, 484, 0, 90)
    assert cam.project((0, 0, 0)) == (242, 242)
    scale = 400 / math.sqrt(48)
    assert cam.project((1, -1, 0)) == (242 + scale, 242 + scale)
    assert cube.pick(cam, 242 + scale * 1.5, 242 - scale * 0.5, 2, 3)["id"] == 59
    assert cube.pick(cam, 242, 242, 0, 1) is None
    assert cube.pick(cam, *cam.project((2, 0, 0)), 2, 1) is None
    assert cube.pick(cam, *cam.project((-2, 0, 0)), 2, 1)["ijk"] == (0, 2, 1)
    doc.update(shape=[11, 9, 3], origin=[-4, 1, 3], spacing=[2, 3, 0.5], values=list(range(297)))
    doc["values"][296] = None
    odd = spatial.Volume(doc)
    cam = spatial.Camera(odd.bounds, 1024, 650, 35, 40)
    for axis, level in enumerate([10, 8, 2]):
        cells = list(odd.cells(axis, level))
        assert len(cells) == 297 // odd.shape[axis]
        hit = odd.pick(cam, *cam.project((17, 26.5, 4.25)), axis, level)
        assert hit["id"] == 296 and hit["value"] is None
    for change in [
        {"values": []},
        {"spacing": [1, 1, 0]},
        {"shape": [True, 9, 3]},
        {"origin": [1, 2, float("inf")]},
        {"shape": [129, 1, 1]},
    ]:
        reject(lambda patch=change: spatial.Volume(dict(doc, **patch)))


def surfaces():
    _, report = spatial.load(examples / "mesh.json")
    before = json.dumps(report)
    model = spatial.Surface(report)
    face = model.faces[0]
    assert face.normal() == 1
    assert spatial.clipped(face.vertices, 0, 0) == []
    poly = spatial.clipped(face.vertices, 0, 2)
    assert poly == [(1, 2, 0), (2, 2, 0), (2, 2.5, 0), (1, 3, 0)]
    for yaw, pitch in [(0, 90), (46, 24), (-95, -22)]:
        cam = spatial.Camera(model.bounds, 700, 540, yaw, pitch)
        hit = model.pick(cam, *cam.project((1.5, 2.25, 0)), 0, 2)
        assert hit["id"] == 0 and all(
            math.isclose(a, b, abs_tol=1e-12)
            for a, b in zip(hit["barycentric"], [0.5, 0.25, 0.25], strict=True)
        )
        assert not model.pick(cam, *cam.project((2.25, 2.25, 0)), 0, 2)
        assert not model.pick(cam, *cam.project((1.5, 2.25, 0)), 1, 2.1)
    assert json.dumps(report) == before
    doc = json.loads((examples / "mesh.json").read_bytes())
    copies = 257
    overlap = dict(
        doc,
        vertices=doc["vertices"] * copies,
        faces=[[3 * i, 3 * i + 1, 3 * i + 2] for i in range(copies)],
        constraints=[
            dict(e, vertices=[3 * i + j for j in e["vertices"]])
            for i in range(copies)
            for e in doc["constraints"]
        ],
    )
    stacked = spatial.Surface(Mesh(overlap).run())
    assert stacked.pick(cam, *cam.project((1.5, 2.25, 0)), 0, None)["id"] == 256
    doc["vertices"][2]["velocity"] = [1, -6]
    inverted = spatial.Surface(Mesh(doc).run(), True).faces[0]
    assert inverted.mask == 2 and inverted.normal() == -1
    doc["vertices"][2]["velocity"] = [1, -2]
    bad = Mesh(doc).run()
    assert bad["failure"]["face_mask"] == [1]
    failed.write_text(json.dumps(bad))
    _, saved = spatial.load(failed)
    rejected = spatial.Surface(saved, True).faces[0]
    assert rejected.normal() == 0 and rejected.barycentric((1, 1, 0)) is None
    bad["failure"]["face_mask"] = [0]
    damaged.write_text(json.dumps(bad))
    reject(lambda: spatial.load(damaged))
    return report


def desktop(report):
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from runtime.spatial_window import Spatial

    app = W.QApplication([])
    window = Spatial(prefix / "bin")
    window.resize(940, 680)
    window.show()
    app.processEvents()
    canvas = window.canvas

    def screen(point):
        return QPoint(*map(round, canvas.camera().project(point)))

    def click(point):
        QTest.mouseClick(canvas, Qt.LeftButton, pos=screen(point))
        app.processEvents()
        return window.hit

    def capture(name):
        shot = window.grab()
        if os.getenv("REN08_CAPTURE"):
            assert shot.save(str(Path(os.environ["REN08_CAPTURE"]) / (name + ".png")))

    def pixel(point):
        image = canvas.grab().toImage()
        return image.pixelColor(screen(point) * image.devicePixelRatio()).name()

    window.pitch.setValue(90)
    window.yaw.setValue(0)
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key_Space)
    assert window.hit["id"] == 42
    QTest.keyClick(canvas, Qt.Key_Left)
    QTest.keyClick(canvas, Qt.Key_Space)
    assert window.hit["id"] == 41
    window.reset()
    for axis, level in enumerate([1, 2, 3]):
        window.axis.setCurrentIndex(axis)
        window.level.setValue(level)
        assert click((-0.5, 0.5, 1.5))["id"] == 57
    capture("volume")
    missing = json.loads((examples / "volume.json").read_bytes())
    missing["values"][57] = None
    path = tmp / "missing.json"
    path.write_text(json.dumps(missing))
    window.load(path)
    window.level.setValue(3)
    assert click((-0.5, 0.5, 1.5))["value"] is None and "Missing" in window.info.text()
    window.load(examples / "mesh-sheet.json")
    assert len(window.scene.faces) == 2 and "Local CPU model" in window.status.text()
    capture("sheet")
    path = tmp / "mesh.json"
    raw = json.dumps(report)
    path.write_text(raw)
    window.load(path)
    assert "Replayed report" in window.status.text()
    assert pixel((2.25, 2.25, 0)) == "#307699"
    window.level.setValue(50)
    assert pixel((2.25, 2.25, 0)) == "#102c32"
    assert click((1.5, 2.25, 0))["id"] == 0
    assert click((2.25, 2.25, 0)) is None
    start = QPoint(210, 180)
    end = start + QPoint(30, -16)
    QTest.mousePress(canvas, Qt.LeftButton, pos=start)
    QTest.mouseMove(canvas, end)
    QTest.mouseRelease(canvas, Qt.LeftButton, pos=end)
    assert window.yaw.value() == 62 and window.pitch.value() == 50
    assert click((1.5, 2.25, 0))["id"] == 0
    assert path.read_text() == raw and window.report == report
    capture("clipped")
    window.load(failed)
    assert window.failed.isEnabled() and not window.scene.rejected
    window.failed.click()
    assert window.scene.rejected and window.scene.faces[0].mask == 1
    capture("rejected")
    window.load(damaged)
    assert window.scene is None and window.hit is None and "mismatch" in window.status.text()
    if "--device" in sys.argv:
        backend = sys.argv[sys.argv.index("--device") + 1]
        model = json.loads((examples / "mesh-sheet.json").read_bytes())
        model["vertices"][3].update(position=[0, 2], velocity=[0, 0], fixed=True, inverse_mass=0)
        model["vertices"][2]["velocity"] = [0, 0]
        for edge in model["constraints"]:
            edge["group"] = 1
            if edge["vertices"] == [2, 3]:
                edge.update(group=0, rest=3)
        path.write_text(json.dumps(model))
        p = subprocess.run(
            [prefix / "bin/biosphere", "project", "mesh", path, "--backend", backend],
            capture_output=True,
            check=False,
            timeout=30,
        )
        assert p.returncode == 1, p.stderr
        path.write_bytes(p.stdout)
        window.load(path)
        assert window.report["placement"]["dispatches"] == 2 and not window.scene.rejected
        window.failed.click()
        assert window.scene.rejected and window.scene.faces[0].mask == 2
        assert path.read_bytes() == p.stdout
    window.close()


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
    share = prefix / "share/biosphere"
    examples = share / "examples"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.mesh.solver import Mesh
    from runtime import spatial

    failed = tmp / "failed.json"
    damaged = tmp / "damaged.json"
    volumes()
    result = surfaces()
    if "--qt" in sys.argv:
        desktop(result)
