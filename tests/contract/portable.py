"""LIB06. Transfer data alone between two fresh prefixes with different provider paths."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

build = Path(sys.argv[1]).resolve().parent


def install(prefix):
    subprocess.run(
        ["cmake", "--install", build, "--prefix", prefix], check=True, stdout=subprocess.DEVNULL
    )
    return prefix / "bin/biosphere"


def call(*args, reject=False):
    p = subprocess.run(
        [cli, "project", *args],
        cwd=home,
        env={
            "HOME": str(home),
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        },
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert p.returncode == (2 if reject else 0), (args, p.stderr, p.stdout[-256:])
    return p.stderr.decode() if reject else json.loads(p.stdout)


with TemporaryDirectory() as root:
    home = Path(root).resolve()
    cases = {}
    with TemporaryDirectory(dir=home) as source:
        sender = Path(source)
        cli = install(sender)
        share = sender / "share/biosphere"
        for path in sorted((share / "examples/research").glob("*.json")):
            slug = path.stem
            cases[slug] = call("plan", path)["tasks"][0]["experiment"]
            options = ["--optional", share / "sdk-templates/events"] if slug == "explore" else []
            lock = call("template", "pack", path, sender / slug, *options)
            assert str(sender) not in json.dumps(lock)
            shutil.copytree(sender / slug, home / slug)
        assert len(cases) == 4
        unsafe = json.loads(path.read_bytes())
        unsafe["extensions"] = ["../provider"]
        bad = sender / "bad.json"
        bad.write_text(json.dumps(unsafe))
        call("template", "pack", bad, home / "bad", reject=True)
        assert not (home / "bad").exists()
    assert not sender.exists()
    dest = home / "clean prefix"
    cli = install(dest)
    provider = dest / "share/biosphere/sdk-templates/events"
    shutil.rmtree(dest / "share/biosphere/examples/research")
    local = provider.rename(home / "trusted local provider")
    for slug, experiment in cases.items():
        out = home / (slug + " copy")
        report = call("template", "unpack", home / slug, out)
        assert call("plan", out / "project.json")["tasks"][0]["experiment"] == experiment
        if slug == "explore":
            assert report["optional"]["status"] == "missing"
            assert not (out / "optional-project.json").exists()
            call("submit", home / "base", out / "project.json")
            assert call("run", home / "base")["tasks"]["explore/laws"]["state"] == "completed"
    kit = home / "explore"
    assert not list(kit.glob("*.py"))
    manifest = local / "manifest.json"
    original = manifest.read_bytes()
    manifest.write_text(json.dumps(dict(json.loads(original), version="2")))
    mismatch = call("template", "unpack", kit, home / "older", "--provider", local)["optional"]
    assert mismatch["status"] == "incompatible" and "version" in mismatch["reason"]
    assert not (home / "older/optional-project.json").exists()
    manifest.write_bytes(original)
    output = home / "enabled"
    result = call("template", "unpack", kit, output, "--provider", local)
    assert result["optional"]["status"] == "available"
    call("template", "unpack", kit, output, reject=True)
    optional = output / "optional-project.json"
    engine = local / "engine.py"
    trusted = engine.read_bytes()
    marker = home / "executed"
    engine.write_text(f"open({str(marker)!r},'w').close()")
    # Even an exact match must not import a module while opening the exchange.
    inert = home / "inert"
    call("template", "pack", kit / "project.json", inert, "--optional", local)
    assert (
        call("template", "inspect", inert, "--provider", local)["optional"]["status"] == "available"
    )
    call("template", "unpack", inert, home / "inert copy", "--provider", local)
    assert not marker.exists()
    assert "sha256" in call("template", "inspect", kit, "--provider", local)["optional"]["reason"]
    assert "changed since unpacking" in call("plan", optional, reject=True)
    assert not marker.exists()
    engine.write_bytes(trusted)
    recipe = output / "optional.json"
    raw = recipe.read_bytes()
    recipe.write_bytes(raw + b" ")
    assert "changed since unpacking" in call("plan", optional, reject=True)
    recipe.write_bytes(raw)
    call("submit", home / "plugin", optional)
    assert call("run", home / "plugin")["tasks"]["optional/demo"]["state"] == "completed"

    # A consistent but forged asset lock cannot replace regenerated initial conditions.
    starts = kit / "starts.json"
    raw = starts.read_bytes()
    starts.write_bytes(b"{}")
    lock = kit / "lock.json"
    before = lock.read_bytes()
    data = json.loads(before)
    data["assets"][starts.name] = {"bytes": 2, "sha256": hashlib.sha256(b"{}").hexdigest()}
    lock.write_text(json.dumps(data))
    assert "incompatible template lock" in call("template", "inspect", kit, reject=True)
    lock.write_bytes(before)
    starts.unlink()
    call("template", "unpack", kit, home / "missing", reject=True)
    assert not (home / "missing").exists()
    starts.symlink_to(home / "explore copy/starts.json")
    assert "linked" in call("template", "inspect", kit, reject=True)
    starts.unlink()
    starts.write_bytes(raw)
    (kit / "engine.py").write_text(f"open({str(marker)!r},'w').close()")
    assert "unexpected template entry" in call("template", "inspect", kit, reject=True)
    assert not marker.exists()
