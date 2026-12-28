#!/usr/bin/env python3
"""Create or install a relocatable Biosphere kit on a compatible host."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FORMAT = "biosphere.offline.v1"
MARKER = "biosphere-package.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inventory(root):
    require(root.is_dir() and not root.is_symlink(), "expected a real directory")
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        require(not path.is_symlink(), f"linked entry {rel}")
        if path.is_dir():
            files[rel] = "directory"
        else:
            require(path.is_file(), f"special entry {rel}")
            files[rel] = [
                path.stat().st_mode & 0o111,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            ]
    return files


def check_kit(kit):
    receipt = kit / MARKER
    require(receipt.is_file() and not receipt.is_symlink(), "missing package receipt")
    doc = json.loads(receipt.read_bytes())
    require(
        doc["format"] == FORMAT
        and doc["system"] == platform.system()
        and doc["machine"] == platform.machine(),
        "incompatible package",
    )
    require(
        doc["files"] == inventory(kit / "payload")
        and MARKER not in doc["files"]
        and "bin/biosphere" in doc["files"],
        "package contents changed",
    )
    return doc


def publish(stage, dest):
    dest.mkdir()
    try:
        stage.replace(dest)
    except OSError:
        dest.rmdir()
        raise


def fresh(path):
    require(not path.exists() and not path.is_symlink(), "choose a new directory")
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def pack(build, kit):
    kit = fresh(kit)
    build = build.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=kit.parent) as tmp:
        stage = Path(tmp) / "kit"
        payload = stage / "payload"
        stage.mkdir()
        env = dict(os.environ)
        for key in ("DESTDIR", "CMAKE_INSTALL_MODE"):
            env.pop(key, None)
        subprocess.run(["cmake", "--install", build, "--prefix", payload], env=env, check=True)
        shutil.copyfile(__file__, stage / "setup.py")
        doc = {
            "format": FORMAT,
            "system": platform.system(),
            "machine": platform.machine(),
            "build": json.loads((build / "build-info.json").read_bytes()),
            "files": inventory(payload),
        }
        (stage / MARKER).write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n")
        check_kit(stage)
        publish(stage, kit)


def expected_files(kit):
    files = check_kit(kit)["files"]
    files[MARKER] = [0, hashlib.sha256((kit / MARKER).read_bytes()).hexdigest()]
    return files


def install(kit, prefix):
    require(not prefix.resolve().is_relative_to(kit), "install outside the kit")
    prefix = fresh(prefix)
    expected = expected_files(kit)
    with tempfile.TemporaryDirectory(dir=prefix.parent) as tmp:
        stage = Path(tmp) / "installation"
        shutil.copytree(kit / "payload", stage, symlinks=True)
        shutil.copyfile(kit / MARKER, stage / MARKER)
        require(inventory(stage) == expected, "incomplete installation")
        subprocess.run([stage / "bin/biosphere", "version"], check=True, timeout=30)
        publish(stage, prefix)


def remove(kit, prefix):
    require(not prefix.is_symlink(), "linked prefix")
    prefix = prefix.resolve(strict=True)
    require(not prefix.is_relative_to(kit) and not kit.is_relative_to(prefix), "overlapping paths")
    expected = expected_files(kit)
    require(inventory(prefix) == expected, "unmanaged or modified prefix, nothing removed")
    # Only remove known entries. A concurrent new file must survive even if rmdir fails.
    for rel in sorted(expected, reverse=True):
        path = prefix / rel
        if expected[rel] == "directory":
            path.rmdir()
        else:
            path.unlink()
    prefix.rmdir()


def main():
    require(sys.version_info >= (3, 10), "use Python 3.10 or later")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    if Path(__file__).name == "offline.py":
        package = commands.add_parser("pack")
        package.add_argument("build", type=Path)
        package.add_argument("kit", type=Path)
    else:
        for name in ("install", "remove"):
            commands.add_parser(name).add_argument("prefix", type=Path)
    args = parser.parse_args()
    if args.command == "pack":
        pack(args.build, args.kit)
    elif args.command == "install":
        install(ROOT, args.prefix)
    else:
        remove(ROOT, args.prefix)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
