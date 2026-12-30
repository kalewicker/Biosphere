"""Installed Atlas selection, matched controls and native execution."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Unexpected Atlas admission")


def check():
    atlas.examples(store)
    ids = {m["name"]: k for k, m in store.entries()}
    block, glider = ids["Block"], ids["Glider"]
    clone = store.clone(block, "Block copy")
    photo = store.add(
        "Photo",
        museum.photograph(atlas.World(museum.source(store.get(block)), {}), b"\x89PNG\r\n\x1a\n"),
    )
    fit = atlas.fit(store)
    assert fit["excluded"] == {photo: "photograph"}
    assert fit["rows"][block]["raw"] == [4, 4, 0, 0, 4]
    assert atlas.neighbors(fit, block, "Euclidean")[0] == (0, clone)
    assert (
        atlas.project(fit, "Initial and final")[block]
        == atlas.project(fit, "Initial and final")[clone]
    )
    assert fit["rows"][glider]["raw"] == [5, 5, 0, 4, 5]
    # Check all five components of the exact standardized distance.
    metric = {uid: d for d, uid in atlas.neighbors(fit, block, "Euclidean")}
    expected = (
        sum(
            ((a - b) / s) ** 2
            for a, b, (_, s) in zip(
                [4, 4, 0, 0, 4], [5, 5, 0, 4, 5], fit["normalizer"], strict=True
            )
        )
        ** 0.5
    )
    assert abs(metric[glider] - expected) < 1e-12
    assert atlas.neighbors(fit, block, "Manhattan") != atlas.neighbors(fit, block, "Euclidean")

    def freeze(keys):
        return atlas.freeze(fit, keys, "Range and mean", "Euclidean", 76)

    reject(lambda: freeze([block, clone]))
    reject(lambda: freeze(list(ids.values())))
    study = freeze([block, glider])
    assert study == freeze([glider, block])
    assert len({fit["rows"][uid]["state"] for pair in study["pairs"] for uid in pair.values()}) == 4
    atlas.pins(store, study)
    store.clone(glider, "Another glider")
    reopened = museum.Museum(studio.Library(tmp / "library", binary))
    assert atlas.pins(reopened)[atlas.digest(study)] == study
    root = tmp / "Atlas campaign"
    reject(
        lambda: atlas.create(
            store, root, dict(study, pairs=[dict(study["pairs"][0], random=clone)])
        )
    )
    assert not root.exists()
    atlas.create(reopened, root, study)
    assert json.loads((root / "atlas/selection.json").read_bytes()) == study
    run(root, study)


def run(root, study):
    def project(action):
        result = subprocess.run(
            [binary / "biosphere", "project", action, root],
            capture_output=True,
            timeout=60,
            check=False,
        )
        assert not result.returncode, result.stderr[-500:]
        return json.loads(result.stdout)

    p = atlas.Project(root, binary)
    pending = atlas.results(p)
    assert all("selected_minus_random" not in r for r in pending["pairs"])
    jobs = project("run")["tasks"]
    assert len(jobs) == 2 * len(study["pairs"])
    before = project("status")
    project("reindex")
    after = project("status")
    assert before["head"] == after["head"] and before["tasks"] == after["tasks"]
    summary = atlas.results(p)
    for i, pair in enumerate(study["pairs"]):
        match = summary["pairs"][i]
        for arm, uid in pair.items():
            key = "atlas_" + atlas.digest(study)[:32] + f"/{arm}_{i}_{uid[:16]}"
            row = atlas.Project(root, binary).inspect(key)
            assert row["state"] == "completed", row["state"]
            a = row["attempts"][0]
            report = a["report"]
            data = store.get(uid)
            initial = atlas.clip(data)[0]
            assert len(report["runs"]) == 2
            for r, trace in zip(report["runs"], report["life"], strict=True):
                frame = museum.life_frame(
                    initial.width, initial.height, r["treatment"] == "torus", 0, initial.raw[28:]
                )
                counts = []
                for _ in range(49):
                    counts.append(sum(frame.raw[28:]))
                    frame = atlas.step(frame)
                assert trace["counts"] == counts and r["value"] == counts[-1]
                assert match[arm]["final"][r["treatment"]] == counts[-1]
        for boundary in ("torus", "wall"):
            assert (
                match["selected_minus_random"][boundary]
                == match["selected"]["final"][boundary] - match["random"]["final"][boundary]
            )
    (root / "atlas/selection.json").write_text(json.dumps(dict(study, seed=188)))
    reject(lambda: atlas.results(p))


def desktop():
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import QPoint, Qt, QTimer
    from PySide6.QtTest import QTest

    from runtime.atlas_window import Atlas
    from runtime.studio_window import Home

    app = W.QApplication([])
    home = Home(lib)
    home.show()
    w = Atlas(home)
    w.show()
    app.processEvents()
    uid = next(k for k in w.keys if w.names[k] == "R pentomino")
    pt = w.map.points[uid].toPoint()
    QTest.mousePress(w.map, Qt.LeftButton, pos=pt + QPoint(-8, -8))
    for corner in [(8, -8), (8, 8), (-8, 8)]:
        QTest.mouseMove(w.map, pt + QPoint(*corner))
    QTest.mouseRelease(w.map, Qt.LeftButton, pos=pt + QPoint(-8, -8))
    assert w.selected() == [uid], w.selected()
    ordered = [w.near.item(i).text() for i in range(w.near.count())]
    w.axes.setCurrentIndex(2)
    assert w.selected() == [uid] and ordered == [
        w.near.item(i).text() for i in range(w.near.count())
    ]
    w.slider.setValue(9)
    assert all(v.frame.tick == 9 for _, v in w.views)
    w.pin.click()
    frozen = w.freeze()
    w.query.setText("Block")
    assert not w.selected()
    w.recall()
    assert w.freeze() == frozen
    app.processEvents()
    if os.getenv("UI17_CAPTURE"):
        assert w.grab().save(os.environ["UI17_CAPTURE"])
    root = tmp / "desktop"

    def confirm():
        dialog = app.activeModalWidget()
        if dialog:
            dialog.accept()

    with (
        patch.object(home, "destination", return_value=root),
        patch.object(home, "action") as action,
    ):
        QTimer.singleShot(100, confirm)
        w.study.click()
        assert action.call_count == 1, w.status.text()
        assert action.call_args.args[1] == "Run queued tasks"
    run(root, frozen)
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
    from runtime import atlas, museum, studio

    lib = studio.Library(tmp / "library", binary)
    store = museum.Museum(lib)
    check()

    if "--qt" in sys.argv:
        desktop()
