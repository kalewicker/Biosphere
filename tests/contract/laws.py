"""Installed tick-boundary law patches, rule-bearing snapshots and verified replay."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
backend = sys.argv[2]


def run(*args, device=backend, error=None):
    p = subprocess.run(
        [cli, "project", "laws", *map(str, args), "--backend", device],
        capture_output=True,
        timeout=40,
        check=False,
    )
    if error:
        assert p.returncode and error in p.stderr.decode() and not p.stdout, (args, p.stderr)
        return
    assert p.returncode == 0, (args, p.stderr)
    return json.loads(p.stdout)


def freeze(source):
    return (
        source.split("emit:")[0].replace("version: 1", "version: 2")
        + "emit:\n  next.alive: {var: alive}\nlimits: {instructions: 32, emits: 1}\n"
    )


def versions(replay):
    return [(r["from"], r["until"], r["version"]) for r in replay["transitions"]]


def check():
    first = tmp / "base.json"
    edited = tmp / "edited.json"
    recovered = tmp / "restored.json"
    draft = tmp / "draft.yaml"
    other = tmp / "continuation.json"
    failed = tmp / "failed.json"
    templates = prefix / "share/biosphere/sdk-templates"
    source = templates / "local.yaml"
    draft.write_text(freeze(source.read_text()))
    root = run("start", source, templates / "world.yaml", first)
    before = first.read_bytes()
    changed = run("fork", first, 12, edited, "--rule", draft, "--expect", root["head"])
    restored = run("fork", edited, 16, recovered, "--restore", 1)
    assert first.read_bytes() == before and changed["branches"] == restored["branches"][:2]
    history = laws.load(recovered)
    a, b, c = history["branches"]
    assert c["program"] == a["program"] and c["parent"] == b["head"]
    assert b["checkpoint_sha256"] == digest(laws.snapshot(laws.load(first), 12))
    assert b["bits"] == [a["bits"][12]] * 37 and a["bits"][12] != a["bits"][13]
    assert c["bits"] == a["bits"][12:45]
    assert c["bits"][0] != a["bits"][16]
    assert [laws.snapshot(history, t)["version"] for t in (11, 12, 15, 16)] == [1, 2, 2, 1]
    run("fork", recovered, 12, other, "--branch", 0)
    control = laws.load(other)["branches"][-1]
    assert (
        control["bits"] == a["bits"][12:] and control["checkpoint_sha256"] == b["checkpoint_sha256"]
    )
    for tick in (0, 47):
        edge = tmp / f"edge-{tick}.json"
        run("fork", first, tick, edge, "--rule", draft)
        assert versions(run("replay", edge, "--from-tick", tick)) == [(tick, 48, 2)]
        assert laws.load(edge)["branches"][-1]["bits"] == [a["bits"][tick]] * (49 - tick)
    run("fork", edited, 12, failed, error="expected integer")
    run("fork", edited, 48, failed, error="expected integer")
    run("fork", edited, 15, failed, "--rule", draft, error="Increase the rule version")
    run("fork", edited, 15, failed, "--restore", 9, error="Unknown historical version")
    run("fork", first, 12, failed, "--expect", changed["head"], error="Unexpected history head")
    run("fork", first, 12, first, error="File exists")
    assert first.read_bytes() == before
    for old, new, reason in [
        ("32", "64", "exceeds original authority"),
        ("life.local", "other", "law ID"),
        ("var: alive", "var: missing", "unbound variable"),
    ]:
        draft.write_text(freeze(source.read_text()).replace(old, new))
        run("fork", first, 12, failed, "--rule", draft, error=reason)
        assert not failed.exists()
    # The archive needs neither the old files nor the authoring workspace.
    first.rename(tmp / "moved")
    edited.rename(tmp / "moved-edit")
    draft.write_text("invalid")
    assert versions(run("replay", recovered, "--from-tick", 11)) == [
        (11, 12, 1),
        (12, 16, 2),
        (16, 48, 1),
    ]
    assert versions(run("replay", recovered, "--from-tick", 12, device="cpu")) == [
        (12, 16, 2),
        (16, 48, 1),
    ]
    assert versions(run("replay", recovered, "--from-tick", 16)) == [(16, 48, 1)]
    for index, version in enumerate((1, 2, 1)):
        r = run("replay", recovered, "--branch", index, "--from-tick", 20)
        assert (
            versions(r) == [(20, 48, version)] and r["head"] == history["branches"][index]["head"]
        )
    # Rehashing an incorrect snapshot or checkpoint binding cannot pass semantic replay.
    bad = tmp / "damaged.json"
    for key, value in (
        ("bits", ["0" * 99] * 33),
        ("checkpoint_sha256", "0" * 64),
        ("parent", a["head"]),
    ):
        forged = laws.load(recovered)
        row = forged["branches"][-1]
        row[key] = value
        bad.write_text(json.dumps(forged))
        run("replay", bad, error="checksum mismatch")
        del row["head"]
        row["head"] = digest(row)
        bad.write_text(json.dumps(forged))
        run("replay", bad, error="Replay diverged")
    assert laws.load(recovered)["branches"][-1]["head"] == restored["head"]


def desktop():
    from PySide6.QtWidgets import QApplication, QFileDialog

    from runtime.law_window import RuleLab
    from runtime.studio import Library
    from runtime.studio_window import STYLE, Home

    app = QApplication([])
    app.setStyleSheet(STYLE)
    home = Home(Library(tmp / "library", cli.parent))
    with patch.object(RuleLab, "exec", new=lambda w: w.show()):
        home.laws.click()
    window = home.findChild(RuleLab)

    def wait():
        deadline = time.monotonic() + 12
        while window.pending and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        assert not window.pending, window.status.text()

    wait()
    templates = prefix / "share/biosphere/sdk-templates"
    with patch.object(
        QFileDialog,
        "getOpenFileName",
        side_effect=[(str(templates / "local.yaml"), ""), (str(templates / "world.yaml"), "")],
    ):
        window.new_button.click()
    wait()
    assert window.tick.value() == 12 and window.apply.isEnabled(), window.status.text()
    source = window.text.toPlainText()
    window.text.setPlainText(freeze(source).replace("var: alive", "var: missing"))
    window.apply.click()
    wait()
    assert "unbound variable" in window.status.text() and window.branch.count() == 1
    window.text.setPlainText(freeze(source))
    window.apply.click()
    wait()
    assert window.branch.count() == 2 and window.tick.value() == 13, window.status.text()
    assert window.views[0].frame.raw != window.views[1].frame.raw
    window.tick.setValue(12)
    assert window.views[0].frame.raw == window.views[1].frame.raw
    window.tick.setValue(16)
    assert window.restore.isEnabled()
    if os.getenv("RUL03_CAPTURE"):
        assert window.grab().save(os.environ["RUL03_CAPTURE"])
    window.text.insertPlainText("# preserve draft\n")
    pending = window.text.toPlainText()
    window.branch.setCurrentIndex(0)
    window.branch.setCurrentIndex(1)
    assert window.text.toPlainText() == pending
    window.undo.click()
    window.tick.setValue(16)
    window.restore.click()
    wait()
    assert window.branch.count() == 3 and window.text.toPlainText() == source
    window.tick.setValue(12)
    window.replay.click()
    wait()
    assert "v2 from 12 to 16" in window.status.text()
    out = tmp / "gui.json"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
        window.save_button.click()
    assert laws.load(out) == window.history
    window.close()
    window = RuleLab(home)
    window.show()
    wait()
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(out), "")):
        window.open_button.click()
    wait()
    assert window.branch.count() == 3
    window.branch.setCurrentIndex(0)
    assert window.text.toPlainText() == source and not window.apply.isEnabled()
    window.close()
    window = RuleLab(home)
    window.show()
    wait()
    schedule = prefix / "share/biosphere/examples/regional-life.yaml"
    with patch.object(
        QFileDialog,
        "getOpenFileName",
        side_effect=[(str(schedule), ""), (str(templates / "world.yaml"), "")],
    ):
        window.new_button.click()
    wait()
    window.tick.setValue(8)
    assert "invert × 2" in window.details.text() and "freeze × 14" in window.details.text()
    assert window.apply.isEnabled() and not window.visual.isEnabled()
    window.tick.setValue(10)
    assert "freeze × 16" in window.details.text() and "invert" not in window.details.text()
    window.dirty = False
    window.close()
    home.close()
    app.processEvents()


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
    cli = prefix / "bin/biosphere"
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from runtime import laws
    from runtime.plan import digest

    check()
    if "--qt" in sys.argv:
        desktop()
