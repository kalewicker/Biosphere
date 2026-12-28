"""SYS24–25. Uninstall, move and verify legacy project evidence without providers."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def files(folder):
    return {
        p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def run(*args, code=0):
    p = subprocess.run(
        args, cwd=home, env=env, text=True, capture_output=True, timeout=40, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-400:])
    return p.stdout if code == 0 else p.stderr


def project(*args, fail=False):
    out = run(cli, "project", *args, code=2 if fail else 0)
    return out if fail else json.loads(out)


def isolate(folder):
    folder.mkdir()
    (folder / "python3").symlink_to(sys.executable)
    return {
        "HOME": str(folder),
        "TMPDIR": str(folder),
        "PATH": str(folder) + os.pathsep + os.defpath,
    }


with TemporaryDirectory() as work:
    tmp = Path(work).resolve()
    kit = tmp / "offline kit"
    subprocess.run(
        [sys.executable, ROOT / "scripts/offline.py", "pack", Path(sys.argv[1]).resolve(), kit],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    home = tmp / "sender"
    env = isolate(home)
    setup = kit / "setup.py"
    prefix = tmp / "first install"
    cli = prefix / "bin/biosphere"
    run(sys.executable, setup, "install", prefix)
    assert "new directory" in run(sys.executable, setup, "install", prefix, code=1)
    share = prefix / "share/biosphere"
    life = share / "examples/life.yaml"
    run(cli, "run", life, "starter")
    assert [
        r["value"] for r in json.loads((home / "starter/reports/summary.json").read_bytes())["runs"]
    ] == [5, 4]

    plugin = home / "external"
    shutil.copytree(share / "sdk-templates/sandpile", plugin)
    spec = plugin / "manifest.json"
    metadata = json.loads(spec.read_bytes())
    metadata.update(id="archived.grains", module="historical.py")
    spec.write_text(json.dumps(metadata))
    (plugin / "engine.py").rename(plugin / "historical.py")
    recipe = home / "pinned.yaml"
    recipe.write_text(life.read_text().replace("  keep:", "  pinned_ticks: [24]\n  keep:"))
    manifest = plugin / "project.json"
    plan = json.loads(manifest.read_bytes())
    plan["limits"].update(host_mib=1024, disk_mib=512)
    plan["tasks"].append({"kind": "study", "id": "life", "recipe": str(recipe)})
    manifest.write_text(json.dumps(plan))
    lab = home / "research"
    project("submit", lab, manifest)
    result = project("run", lab)
    saved = project("inspect", lab, "demo/pile")["attempts"][0]["report"]
    assert saved["runs"][0]["samples"]
    checkpoints = list(lab.rglob("24.life"))
    assert len(checkpoints) == 2
    # Reproduce the journal layout preceding project_identity.
    with closing(sqlite3.connect(lab / "journal.sqlite")) as db, db:
        db.execute("DROP TABLE project_identity")
    before = files(lab)
    pin = home / "calibration data.bin"
    pin.write_bytes(bytes(range(256)))
    shutil.rmtree(plugin)
    out = tmp / "portable"
    bad = tmp / "invalid"
    project("export", lab, lab / "nested", fail=True)
    project("export", lab, bad, "--pin", pin, "--pin", pin, fail=True)
    link = home / "link"
    link.symlink_to(pin)
    project("export", lab, bad, "--pin", link, fail=True)
    assert not bad.exists()
    receipt = project("export", lab, out, "--pin", pin)
    project("export", lab, out, fail=True)
    assert receipt["head"] == result["head"]
    assert (
        receipt["migration_sha256"]
        == hashlib.sha256((out / "migration.json").read_bytes()).hexdigest()
    )
    assert files(lab) == before
    for path, sha in before.items():
        if path.parts[0] in ("reports", "attempts", "journal.sqlite"):
            assert hashlib.sha256((out / "original" / path).read_bytes()).hexdigest() == sha
    checkpoint = checkpoints[0]
    raw = checkpoint.read_bytes()
    checkpoint.write_bytes(b"bad")
    assert "changed evidence" in project("export", lab, bad, fail=True)
    assert not bad.exists()
    checkpoint.write_bytes(raw)

    foreign = prefix / "notes"
    foreign.write_text("keep")
    assert "nothing removed" in run(sys.executable, setup, "remove", prefix, code=1)
    assert foreign.read_text() == "keep" and cli.exists()
    foreign.unlink()
    run(sys.executable, setup, "remove", prefix)
    assert not prefix.exists() and files(lab) == before
    assert json.loads((out / "history.json").read_bytes())["head"] == result["head"]

    # Make the source installation, home, worker and absolute inputs unavailable.
    home.rename(tmp / "disconnected")
    home = tmp / "receiver"
    env = isolate(home)
    moved = home / "transferred history"
    shutil.copytree(out, moved)
    shutil.rmtree(out)
    prefix = home / "second install"
    cli = prefix / "bin/biosphere"
    run(sys.executable, setup, "install", prefix)
    stamp = files(moved)
    expected = receipt["migration_sha256"]
    summary = project("history", moved, "--expect", expected)
    assert summary["project"] is None and summary["head"] == receipt["head"]
    assert summary["pins"] == receipt["pins"]
    task = project("history", moved, "demo/pile", "--expect", expected)
    assert task["attempts"][0]["report"] == saved
    assert json.loads((moved / task["attempts"][0]["report_path"]).read_bytes()) == saved
    assert (moved / "original" / checkpoint.relative_to(lab)).read_bytes() == raw
    assert files(moved) == stamp
    project("history", moved, "--expect", "0" * 64, fail=True)
    asset = moved / "pins" / pin.name
    assert asset.read_bytes() == bytes(range(256))
    asset.write_bytes(b"corrupt")
    project("history", moved, fail=True)
    asset.unlink()
    project("history", moved, fail=True)
    asset.symlink_to(cli)
    project("history", moved, fail=True)
    asset.unlink()
    asset.write_bytes(bytes(range(256)))
    run(sys.executable, setup, "remove", prefix)
    assert files(moved) == stamp
    if len(sys.argv) == 3:
        # CI transfers only this synthetic example and its installation kit.
        send = Path(sys.argv[2])
        send.mkdir()
        shutil.copytree(kit, send / "kit")
        shutil.copytree(moved, send / "history")
        (send / "expected.json").write_text(json.dumps(saved))
    (kit / "payload/bin/biosphere").write_bytes(b"bad")
    assert "package contents changed" in run(sys.executable, setup, "install", prefix, code=1)
    assert not prefix.exists()
