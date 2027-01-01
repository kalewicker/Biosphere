"""Wrap a verified macOS offline kit in a relocatable development application."""

import argparse
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import offline


def package(kit, destination):
    offline.require(sys.platform == "darwin", "build on macOS")
    offline.require(destination.suffix == ".app", "expected a .app destination")
    kit = kit.resolve(strict=True)
    destination = offline.fresh(destination)
    offline.require(not destination.is_relative_to(kit), "choose a destination outside the kit")
    receipt = offline.check_kit(kit)
    offline.require(
        "share/biosphere/project-runtime/runtime/studio_window.py" in receipt["files"],
        "Studio missing",
    )
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        app = Path(tmp) / destination.name
        contents = app / "Contents"
        launcher = contents / "MacOS/Biosphere"
        launcher.parent.mkdir(parents=True)
        subprocess.run(
            [
                "xcrun",
                "clang",
                "-fobjc-arc",
                "-framework",
                "AppKit",
                Path(__file__).resolve().parents[1] / "apps/macos/main.m",
                "-o",
                launcher,
            ],
            check=True,
        )
        info = {
            "CFBundleExecutable": "Biosphere",
            "CFBundleIdentifier": "com.kalewicker.Biosphere",
            "CFBundleName": "Biosphere",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": receipt["build"]["biosphere"].split("-")[0],
            "CFBundleVersion": "1",
            "NSHighResolutionCapable": True,
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        target = contents / "Resources/kit"
        shutil.copytree(kit / "payload", target / "payload", symlinks=True)
        shutil.copyfile(kit / offline.MARKER, target / offline.MARKER)
        offline.require(offline.check_kit(target) == receipt, "kit changed while packaging")
        subprocess.run([target / "payload/bin/biosphere", "version"], check=True, timeout=30)
        offline.publish(app, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        package(args.kit, args.destination)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
