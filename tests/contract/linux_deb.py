"""Check desktop staging locally and the installed GUI on a disposable Debian host."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import linux_deb


def missing(launcher, home):
    result = subprocess.run(
        [launcher],
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 1 and "PySide6-Essentials 6.12.1" in result.stderr, result


def staged(home):
    root = home / "desktop"
    linux_deb.desktop(root, "0.1.0~dev-1")
    entry = (root / "usr/share/applications/biosphere-studio.desktop").read_text().splitlines()
    assert "Exec=/usr/bin/biosphere-studio" in entry
    assert "Depends: biosphere (= 0.1.0~dev-1)," in (root / "DEBIAN/control").read_text()
    launcher = root / "usr/bin/biosphere-studio"
    missing(launcher, home)
    env = home / ".local/share/biosphere/studio-env/bin"
    env.mkdir(parents=True)
    (env / "python3").symlink_to("/usr/bin/false")
    missing(launcher, home)


def installed(home):
    launcher = "/usr/bin/biosphere-studio"
    missing(launcher, home)
    env = home / ".local/share/biosphere/studio-env"
    env.parent.mkdir(parents=True)
    env.symlink_to(sys.prefix)
    library = home / "private library"
    process = subprocess.Popen(
        [launcher, "--library", library], cwd=home, env=dict(os.environ, HOME=str(home))
    )
    try:
        deadline = time.monotonic() + 30
        while not (library / "studio.sqlite").exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        time.sleep(1)
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(timeout=10)


with tempfile.TemporaryDirectory(prefix="Debian home ") as tmp:
    staged(Path(tmp))
with tempfile.TemporaryDirectory(prefix="Studio user ") as tmp:
    if sys.argv[1:] == ["--installed"]:
        installed(Path(tmp))
