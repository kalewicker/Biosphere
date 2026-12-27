"""Installation ownership, replacement and damage checks in a disposable prefix."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import clean


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid tree accepted")


def install(path, version):
    path.mkdir(parents=True)
    (path / "worker").write_text(version)
    receipt = {"format": clean.FORMAT, "preset": "cpu-dev", "files": clean.inventory(path)}
    (path / clean.RECEIPT).write_text(json.dumps(receipt))


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    dest = root / "cpu-dev"
    stage = root / "stage/new"
    install(stage, "new")
    dest.mkdir()
    rejects(clean.publish, stage, dest, "cpu-dev")
    dest.rmdir()
    install(dest, "original")
    rejects(clean.read_receipt, dest, "cpu-release")
    (dest / "private").write_text("preserve")
    rejects(clean.publish, stage, dest, "cpu-dev")
    assert (dest / "private").read_text() == "preserve"
    (dest / "private").unlink()
    worker = dest / "worker"
    worker.write_text("modified")
    rejects(clean.publish, stage, dest, "cpu-dev")
    worker.unlink()
    worker.symlink_to(stage / "worker")
    rejects(clean.publish, stage, dest, "cpu-dev")
    worker.unlink()
    worker.write_text("original")
    clean.publish(stage, dest, "cpu-dev")
    clean.read_receipt(dest, "cpu-dev")
    assert worker.read_text() == "new"
