"""Installed notebook must survive reruns, bookmark changes and a missing project."""

import json
import os
import subprocess
import sys
import zipfile
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def rejected(fn):
    try:
        fn()
    except (ValueError, FileExistsError):
        return
    raise AssertionError("Expected refusal")


def desktop():
    from PySide6 import QtWidgets as W

    from runtime.analysis_window import Analysis
    from runtime.laboratory import Laboratory
    from runtime.notebook_window import Editor, Reader
    from runtime.studio_window import Home

    app = W.QApplication([])
    lab = Laboratory(lib, entry, row)
    analysis = Analysis(lab, dataset)
    analysis.show()
    app.processEvents()
    analysis.measure.setCurrentText("live_cells")
    analysis.select(24, 28, 0)
    analysis.seek(25)
    saved = []
    reads = []

    def write(dialog):
        dialog.save.click()
        assert dialog.status.text()
        dialog.title.setText("Boundary")
        dialog.author.setText("Observer")
        dialog.tags.setText("Glider, WALL, glider")
        dialog.body.setPlainText(markdown)
        dialog.marks.setCurrentIndex(1)
        dialog.save.click()
        saved.append(dialog.saved)
        return 1

    def read(dialog):
        assert dialog.text.toPlainText() == markdown
        assert not dialog.plot.pixmap().isNull()
        assert json.loads(dialog.records.toPlainText())["id"] == saved[0]
        dialog.search.setText("not present")
        assert not dialog.entries.count() and not dialog.text.toPlainText()
        dialog.search.setText("WALL")
        assert dialog.entries.count() == 1
        reads.append(True)

    with patch.object(Editor, "exec", write), patch.object(Reader, "exec", read):
        analysis.note.click()
        home = Home(lib)
        home.notebook.click()
        home.close()
    analysis.close()
    lab.close()
    app.processEvents()
    assert len(saved) == 1 and len(reads) == 2
    return saved[0]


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
    from runtime import gallery, studio, visual
    from runtime.analysis import Dataset, Interval
    from runtime.notebook import Notebook, freeze, visual_copy
    from runtime.plan import digest

    lib = studio.Library(tmp / "library", binary)
    root = tmp / "world"
    gallery.create(binary, "boundary", root)
    entry = lib.remember(root)
    project = lib.project(entry)
    before = project.run()["head"]
    row = next(r for r in lib.streams(lib.refresh(entry)) if r["treatment"] == "torus")
    dataset = Dataset(lib, entry, row)
    interval = Interval(dataset.observers["live_cells"], 24, 28)
    marks = visual.Store(lib)
    mark = marks.save(
        visual.World(visual.glider(), None),
        {"hidden": False, "sidebar": True, "speed": 1, "zoom": 1, "pan": [0, 0]},
        "Glider",
    )
    book = Notebook(lib)
    markdown = "## First difference\n\nTick **25**. No recorded frame."
    if "--qt" in sys.argv:
        key = desktop()
    else:
        import base64

        image = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        )
        rejected(lambda: freeze(interval, dataset.provenance, "all", 29, 0, image))
        data = freeze(
            interval,
            dataset.provenance,
            "All started attempts",
            25,
            0,
            image,
            visual_copy(lib, mark, "Glider"),
        )
        key = book.save(
            "Boundary",
            "Observer",
            ["Glider", "WALL", "glider"],
            markdown,
            evidence=data,
            image=image,
        )
    original = book.open(key)
    note, frozen, png = original
    assert note["tags"] == ["glider", "wall"] and note["markdown"] == markdown and note["created"]
    assert (
        frozen["query"]["window"] == [24, 29]
        and frozen["query"]["project_attempt"] == row["attempt"]
    )
    assert frozen["bookmark"]["attempt_id"] == row["worker"] and frozen["bookmark"]["start"] == 25
    assert frozen["bookmark"]["frame_sha256"] is None
    assert frozen["selection"]["samples"] == interval.records()
    assert frozen["selection"]["samples_sha256"] == digest(interval.records())
    assert frozen["visual"]["id"] == mark
    assert project.status()["head"] == before

    manifest = tmp / "repeat.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "name": "repeat",
                "limits": project.status()["limits"],
                "tasks": [
                    {"id": "model", "kind": "study", "recipe": str(root / "starter/study.yaml")}
                ],
            }
        )
    )
    project.submit(manifest)
    assert project.run()["tasks"]["repeat/model"]["state"] == "completed"
    later = next(r for r in lib.streams(lib.refresh(entry)) if r["task"] == "repeat/model")
    assert later["attempt"] != row["attempt"]
    root.rename(tmp / "offline")
    with lib.db() as db:
        db.execute("DELETE FROM visual_marks")
    reopened = Notebook(studio.Library(tmp / "library", binary))
    assert list(reopened.entries("GLIDER")) == [(key, note)]
    assert reopened.open(key) == original
    if "--qt" in sys.argv:
        from runtime.notebook_window import Editor, Reader

        reader = Reader(None, reopened.library, key)
        assert json.loads(reader.records.toPlainText())["evidence"] == frozen

        def revise(dialog):
            dialog.author.setText("Reviewer")
            dialog.body.setPlainText("Rechecked")
            dialog.save.click()
            return dialog.result()

        with patch.object(Editor, "exec", revise):
            reader.revise.click()
        revision = reader.entries.currentData()
        assert revision != key and reader.text.toPlainText() == "Rechecked"
        reader.close()
    else:
        revision = reopened.save("Correction", "Reviewer", ["review"], "Rechecked", parent=key)
    rejected(lambda: book.save("Conflict", "Observer", [], "Stale", parent=key))
    assert reopened.open(revision)[1:] == original[1:] and reopened.open(key) == original
    path = tmp / "all.zip"
    reopened.export(path)
    rejected(lambda: book.export(path))
    with zipfile.ZipFile(path) as z:
        assert json.loads(z.read("index.json"))["notes"] == [revision, key]
        assert z.read(f"notes/{key}.md").decode() == markdown
        ref = note["evidence"]
        assert digest(json.loads(z.read(f"evidence/{ref}.json"))) == ref
        assert sha256(z.read(f"evidence/{ref}.png")).hexdigest() == frozen["plot_sha256"]
        assert len(z.namelist()) == 7
    with lib.db() as db:
        db.execute("UPDATE notebook_evidence SET png=?", (b"damaged",))
    rejected(lambda: reopened.open(key))
    with lib.db() as db:
        db.execute("UPDATE notebook_evidence SET png=?,payload=?", (png, "{}"))
    rejected(lambda: reopened.open(key))
    rejected(lambda: reopened.export(tmp / "bad.zip"))
    assert not (tmp / "bad.zip").exists()
