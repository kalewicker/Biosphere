"""Exercise a moved development bundle with Finder-like PATH and a private library."""

import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(*args, env=None, error=None):
    result = subprocess.run(args, env=env, check=False, capture_output=True, text=True, timeout=90)
    if error is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0 and error in result.stderr, result.stderr
    return result.stdout


def exercise(home, build):
    kit = home / "verified kit"
    app = home / "Studio.app"
    python = [sys.executable, "-B"]
    sys.path.insert(0, str(ROOT / "scripts"))
    import offline

    # CI retains the relocated install after the temporary build tree is gone.
    receipt = build / "biosphere-install.json"
    if receipt.is_file():
        doc = json.loads(receipt.read_bytes())
        shutil.copytree(
            build, kit / "payload", symlinks=True, ignore=shutil.ignore_patterns(receipt.name)
        )
        (kit / offline.MARKER).write_text(
            json.dumps(
                {
                    "format": offline.FORMAT,
                    "system": platform.system(),
                    "machine": platform.machine(),
                    "build": doc["toolchain"],
                    "files": doc["files"],
                }
            )
        )
    else:
        run(*python, ROOT / "scripts/offline.py", "pack", build, kit)
    pack = [*python, ROOT / "scripts/macos_app.py", kit]
    run(*pack, app)
    run(*pack, app, error="choose a new directory")
    (kit / "payload/unexpected").touch()
    run(*pack, home / "bad.app", error="package contents changed")
    assert not (home / "bad.app").exists()

    contents = app.rename(home / "Moved Studio.app") / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundlePackageType"] == "APPL"
    launcher = contents / "MacOS" / info["CFBundleExecutable"]
    env = dict(os.environ, HOME=str(home), PATH="/usr/bin:/bin", QT_QPA_PLATFORM="offscreen")
    run(launcher, "--check", env=env, error="PySide6-Essentials")
    venv = home / "Library/Application Support/Biosphere/studio-env"
    venv.parent.mkdir(parents=True, exist_ok=True)
    venv.symlink_to(sys.prefix)
    assert "--library" in run(launcher, "--check", env=env)
    library = home / "private library"
    process = subprocess.Popen([launcher, "--library", library], env=env, cwd=home)
    try:
        deadline = time.monotonic() + 25
        while not (library / "studio.sqlite").is_file():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        time.sleep(0.5)
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(timeout=10)
    offline.check_kit(contents / "Resources/kit")


with tempfile.TemporaryDirectory(prefix="Studio home ") as tmp:
    exercise(Path(tmp), Path(sys.argv[1]).resolve())
