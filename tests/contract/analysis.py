"""Installed analysis, verified observations and linked Studio interval selection."""

import csv
import json
import os
import subprocess
import sys
import zipfile
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def test_plots(tracks):
    from runtime.plots import difference, envelope, midranks, values

    raw = [0] * 100001
    raw[51437] = 93
    for pixels in (1, 98, 417):
        (run,) = envelope(enumerate(raw), 0, 100000, pixels)
        assert len(run) <= 4 * pixels and (51437, 93) in run
        assert run[0] == (0, 0) and run[-1] == (100000, 0)
    assert envelope(enumerate([5, 8, 9, 6, -2, 3]), 0, 5, 1) == [[(0, 5), (2, 9), (4, -2), (5, 3)]]
    assert envelope([(1, 9), (2, None), (3, 5), (5, 1), (6, float("nan"))], 1, 6, 1) == [
        [(1, 9)],
        [(3, 5)],
        [(5, 1)],
    ]
    assert midranks({0: 1, 1: 1, 2: 3, 3: 3, 4: None}) == {0: 25, 1: 25, 2: 75, 3: 75}
    a, b = tracks
    delta = values(difference(a, b))
    assert delta[24] == 0 and delta[25] == -1 and values(difference(b, a))[25] == 1
    changed = dict(b.samples)
    del changed[21]
    for t, fields in enumerate(
        [
            {"status": "missing"},
            {"fraction": 0.5},
            {"actual_time": 23},
            {"window": [25, 27]},
            {"observed": 0},
        ],
        22,
    ):
        changed[t] = {**changed[t], **fields}
    partial = replace(b, samples=changed)
    assert all(x is None for t, x in values(difference(a, partial)).items() if 21 <= t <= 26)
    for key in ("phase", "clock", "units", "observer", "subject", "normalization"):
        bad = replace(b, definition={**b.definition, key: "different"})
        reject_pair(a, bad)
    reject_pair(a, replace(b, row={**b.row, "seed": 100}))
    reject_pair(a, a)
    if app:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        from runtime.analysis_window import Series

        chart = Series()
        chart.resize(480, 250)
        chart.hatched = True
        chart.load([difference(a, partial)])
        chart.show()
        app.processEvents()
        assert chart.gaps == [[(21, 26)]]
        masked = chart.grab().toImage()
        chart.hatched = False
        assert masked != chart.grab().toImage()
        try:
            chart.load([a, bad])
        except ValueError:
            pass
        else:
            raise AssertionError("Incompatible definitions shared a scale")
        samples = {
            t: {**a.samples[0], "actual_time": t, "window": [t, t + 1], "value": v}
            for t, v in enumerate(raw)
        }
        chart.load([replace(a, samples=samples)])
        rendered = chart.grab().toImage()
        ratio = chart.devicePixelRatioF()
        # Verify the rendered spike halfway up, away from the cursor and zero line.
        x = round(chart.x(51437) * ratio)
        y = round(chart.y(46) * ratio)
        assert any(rendered.pixelColor(k, y).name() == "#007c70" for k in range(x - 3, x + 4))
        pos = QPoint(round(chart.x(51437)), round(chart.y(93)))
        QTest.mouseMove(chart, pos)
        app.processEvents()
        assert "51437" in chart.toolTip() and "93 cells" in chart.toolTip(), chart.toolTip()
        selected = []
        chart.brushed.connect(lambda x, y, i: selected.append((x, y, i)))
        QTest.mouseClick(chart, Qt.LeftButton, pos=pos)
        assert selected == [(51437, 51437, 0)]
        chart.close()


def reject_pair(a, b):
    from runtime.plots import difference

    try:
        difference(a, b)
    except ValueError:
        return
    raise AssertionError("Unsafe subtraction")


def compare_axes(dialog):
    import time

    from runtime.pair_window import PairWindow

    pair = PairWindow(dialog)
    pair.show()
    app.processEvents()
    pair.seek(0, 25)
    assert pair.charts[2].isVisible()
    assert [c.data[0][25] for c in pair.charts] == [5, 4, -1]
    assert all(c.cursor == 25 for c in pair.charts)
    if os.getenv("REN05_CAPTURE"):
        assert pair.grab().save(os.environ["REN05_CAPTURE"])
    pair.boxes[1].setCurrentIndex(0)
    assert pair.charts[2].isHidden()
    if backend == "cpu":
        assert pair.attempt.count() == 2
        pair.attempt.setCurrentIndex(1)
        deadline = time.monotonic() + 10
        while not pair.attempt.isEnabled() and time.monotonic() < deadline:
            time.sleep(0.01)
            app.processEvents()
        assert pair.attempt.isEnabled()
        assert [c.tracks[0].definition["units"] for c in pair.charts[:2]] == [
            "cells",
            "dimensionless",
        ], pair.notice.text()
        assert pair.charts[2].isHidden() and "rank" in pair.readouts[1].text()
        pair.seek(0, 25)
        assert pair.charts[1].cursor == 0
    pair.close()


def desktop(entry, row, slug):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from runtime.analysis_window import Analysis
    from runtime.laboratory import Laboratory

    lab = Laboratory(lib, entry, row)
    lab.show()
    assert lab.analysis.isEnabled()
    dialog = Analysis(lab)
    dialog.show()
    app.processEvents()
    chart = dialog.chart
    if slug == "boundary":
        compare_axes(dialog)

        def point(t, value):
            return QPoint(round(chart.x(t)), round(chart.y(value)))

        QTest.mousePress(chart, Qt.LeftButton, pos=point(22, 5))
        QTest.mouseMove(chart, point(26, 3))
        QTest.mouseRelease(chart, Qt.LeftButton, pos=point(28, 4))
        app.processEvents()
        assert (dialog.slider.minimum(), dialog.slider.maximum()) == (22, 28)
        assert dialog.samples.rowCount(dialog.table.rootIndex()) == 14
        assert dialog.view.frame.tick == 28 and not dialog.view.frame.periodic
        assert dialog.interval.rows[dialog.table.currentIndex().row()] == (28, 1)
        dialog.slider.setValue(25)
        assert dialog.view.frame is None and chart.cursor == 25
        assert dialog.samples.index(dialog.table.currentIndex().row(), 3).data() == "4"
        dialog.table.setCurrentIndex(dialog.samples.index(4, 0))
        assert chart.cursor == dialog.slider.value() == dialog.view.frame.tick == 24
        assert dialog.view.frame.periodic
        if os.getenv("UI10_CAPTURE"):
            assert dialog.grab().save(os.environ["UI10_CAPTURE"])
        path = tmp / "selection.zip"
        dialog.interval.export(path, dialog.dataset.provenance, chart.image(dialog.interval))
        with zipfile.ZipFile(path) as z:
            assert z.read("series.png").startswith(b"\x89PNG")
            manifest = json.loads(z.read("selection.json"))
            assert len(list(csv.DictReader(z.read("trials.csv").decode().splitlines()))) == 2
            assert manifest["window"] == [22, 29] and len(manifest["trials"]) == 2
            assert manifest["samples"] == dialog.interval.records()
            assert len(list(csv.DictReader(z.read("samples.csv").decode().splitlines()))) == 14
        QTest.mouseClick(chart, Qt.LeftButton, pos=point(25, 4))
        assert dialog.interval.rows == [(25, 0), (25, 1)] and dialog.lane == 1
        assert dialog.view.frame is None
        dialog.cohort.setCurrentIndex(2)
        assert len(dialog.interval.tracks) == 1
        dialog.first.setValue(24)
        dialog.last.setValue(28)
        assert len(dialog.interval.rows) == 5
    elif slug == "capacity":
        if row["task"] == "starter/model":
            assert "edge_capacity" in dialog.frame_status.text() and not dialog.view.frame
            dialog.slider.setValue(4)
            assert dialog.view.frame.population == 16
        else:
            dialog.slider.setValue(2)
            assert "inherited" in dialog.frame_status.text() and dialog.view.frame is None
    elif slug == "pulse":
        dialog.measure.setCurrentIndex(1)
        assert dialog.view.mode == 1 and dialog.interval.definition["observer"] == "center_v"
    dialog.close()
    if slug == "boundary":
        from PySide6.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        opened = []

        def accept_analysis():
            active = app.activeModalWidget()
            if isinstance(active, Analysis):
                opened.append(active.dataset.provenance["campaign_id"])
                active.accept()
                loop.quit()

        poll = QTimer()
        poll.timeout.connect(accept_analysis)
        poll.start(50)
        lab.analysis.click()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
        poll.stop()
        assert len(opened) == 1
    lab.close()
    app.processEvents()


def exercise(slug):
    root = tmp / slug
    if backend == "cpu":
        gallery.create(binary, slug, root)
    else:
        recipe = tmp / (slug + ".yaml")
        recipe.write_text(
            (gallery.BUNDLE / slug / "study.yaml")
            .read_text()
            .replace("backend: cpu", "backend: " + backend)
        )
        studio.queue_example(binary, root, recipe)
    entry = lib.remember(root)
    project = lib.project(entry)
    if app and slug == "boundary" and backend == "cpu":
        manifest = tmp / "secondary.json"
        manifest.write_text(
            json.dumps(
                {
                    "version": 1,
                    "name": "secondary",
                    "limits": project.status()["limits"],
                    "tasks": [
                        {
                            "id": "field",
                            "kind": "study",
                            "recipe": str(gallery.BUNDLE / "pulse/study.yaml"),
                        }
                    ],
                }
            )
        )
        project.submit(manifest)
    project.run()
    head = project.status()["head"]
    rows = lib.streams(lib.refresh(entry))
    assert rows
    for row in rows:
        if slug == "boundary" and row["treatment"] != "torus":
            continue
        data = Dataset(lib, entry, row)
        original = json.loads(
            subprocess.check_output([binary / "biosphere", "observe", data.result])
        )
        assert original["backend"] == backend
        for name, tracks in data.observers.items():
            interval = Interval(tracks, original["horizon"], 0)
            dest = tmp / f"{slug}-{row['worker']}-{name}.csv"
            interval.export(dest, data.provenance)
            with dest.open(newline="") as source:
                records = list(csv.DictReader(source))
            for a in original["attempts"]:
                series = next(s for s in a["series"] if s["observer"] == name)
                exported = [r for r in records if r["attempt_id"] == a["attempt_id"]]
                for r, s in zip(exported, series["samples"], strict=True):
                    assert [int(r["start"]), int(r["end"])] == s["window"]
                    assert (r["units"], r["clock"]) == (series["units"], series["clock"])
                    assert r["status"] == s["status"] and r["reason"] == (s["reason"] or "")
                    assert r["value"] == ("" if s["value"] is None else str(s["value"]))
                    assert r["inherited"] == str(s["inherited"]) and r["right_censored"] == str(
                        a["right_censored"]
                    )
            if slug == "capacity" and row["task"] == "starter/model":
                assert records[-1]["reason"] == "edge_capacity" and records[-1]["actual_time"] == ""
                assert records[-1]["right_censored"] == "True" and records[-1]["observed"] == "0"
            if slug == "boundary":
                test_plots(tracks)
                assert not data.world(tracks[0], 25) and data.world(tracks[0], 24).tick == 24
                assert tracks[0].record(25)["value"] == 5
                assert Path(data.evidence(tracks[0], 24)["frame"]).is_file()
            try:
                interval.export(dest, data.provenance)
            except FileExistsError:
                pass
            else:
                raise AssertionError("Existing evidence overwritten")
        if app:
            desktop(entry, row, slug)
    assert project.status()["head"] == head
    if slug == "boundary":
        from runtime import regions
        from runtime.frames import read_frame
        from runtime.plots import difference, values

        parent = next(r for r in rows if r["treatment"] == "torus")
        draft = regions.Draft(read_frame(root, parent, 12)).preview("erase", [(4, 3)])
        fork = regions.submit(project, parent, draft)
        assert project.run()["tasks"][fork]["state"] == "completed"
        branch = next(r for r in lib.streams(lib.refresh(entry)) if r["task"] == fork)
        tracks = Dataset(lib, entry, branch).observers["live_cells"]
        lanes = {t.row["treatment"]: t for t in tracks}
        sham = values(difference(lanes["control"], lanes["sham"]))
        assert min(sham) == 12 and set(sham.values()) == {0}
        assert values(difference(lanes["control"], lanes["intervention"]))[12] == -1
        records = Interval(tracks, 13, 12).records()
        assert len(records) == 6 and all(r["start"] == 12 + r["ordinal"] for r in records)
        assert {r["treatment"] for r in records} == {"control", "sham", "intervention"}
    if slug == "pulse":
        # A changed report cannot be silently substituted for the pinned attempt.
        (data.result / "reports/summary.json").write_text("{}")
        try:
            Dataset(lib, entry, row)
        except ValueError:
            pass
        else:
            raise AssertionError("Modified evidence was accepted")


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
    from runtime import gallery, studio
    from runtime.analysis import Dataset, Interval

    lib = studio.Library(tmp / "library", binary)
    app = None
    if "--qt" in sys.argv:
        from PySide6.QtWidgets import QApplication

        app = QApplication([])
    backend = sys.argv[2] if len(sys.argv) > 2 and not app else "cpu"
    for slug in ("boundary", "capacity", "pulse", "competition"):
        if slug == "capacity" and backend != "cpu":
            continue
        exercise(slug)
