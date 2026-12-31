"""SYS28. Rehearse the installed guide without the checkout on the user's PATH."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BUILD = Path(sys.argv[1]).resolve()


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(work, prefix):
    assert read(work / "plan.json")["tasks"][0]["key"] == "first/boundary"
    assert read(work / "queued.json")["attempts"] == []
    exported = read(work / "export.json")
    assert digest(work / "archive/migration.json") == exported["migration_sha256"]
    history = read(work / "history.json")["attempts"][0]["report"]
    assert [(r["treatment"], r["value"]) for r in history["runs"]] == [("torus", 5), ("wall", 4)]
    squares = read(work / "squares/reports/summary.json")
    assert [r["value"] for r in squares["runs"]] == [1, 4, 9]
    assert len(squares["attempts"]) == 3 and squares["failed_attempts"] == 0
    assert read(work / "squares/study.lock.json")["binary_sha256"] == digest(work / "adapter")
    for name in ("summary.md", "summary.json"):
        assert digest(work / "original-reports" / name) == digest(work / "crash/reports" / name)
    crash = read(work / "crash/reports/summary.json")
    assert [a["seed"] for a in crash["attempts"]] == [1, 2, 2, 3]
    assert crash["attempts"][1]["reason"] == "worker_signal"
    assert crash["retried"] == crash["failed_attempts"] == 1
    assert [r["value"] for r in crash["runs"]] == [1, 4, 9]
    parent, child = [read(work / d / "reports/summary.json") for d in ("parent", "child")]
    assert child["restore"]["parent"] == parent["campaign_id"]
    assert len(parent["life"]) == len(child["life"]) == 2
    for a, b in zip(parent["life"], child["life"], strict=True):
        assert len(b["counts"]) == 37 and a["counts"][12:] == b["counts"]
        assert b["sha256"] == {str(i): a["sha256"][str(i)] for i in range(12, 49, 4)}
    for plugin in ("torus", "count"):
        cache = (work / plugin / "build/CMakeCache.txt").read_text()
        assert f"BIOSPHERE_INCLUDE:PATH={prefix}/include" in cache
        assert f"BIOSPHERE_CLI:FILEPATH={prefix}/bin/biosphere" in cache
    observed = read(work / "counts.json")
    assert observed["observer"]["operation"] == "population.v1"
    frames = observed["frames"]
    assert [f["tick"] for f in frames] == list(range(17))
    assert frames[0]["value"] == 9
    assert all(f["value"] == f["bits"].count("1") for f in frames)


with TemporaryDirectory(prefix="Biosphere first use ") as tmp:
    home = Path(tmp).resolve()
    kit = home / "offline kit"
    subprocess.run(
        [sys.executable, ROOT / "scripts/offline.py", "pack", BUILD, kit],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    prefix = home / "application"
    tools = [
        Path(sys.executable).parent,
        Path(shutil.which("cmake")).parent,
        Path("/usr/bin"),
        Path("/bin"),
    ]
    env = {"HOME": str(home), "PATH": os.pathsep.join(map(str, tools)), "TMPDIR": str(home)}

    def setup(action):
        subprocess.run(
            [sys.executable, kit / "setup.py", action, prefix],
            check=True,
            cwd=home,
            env=env,
            timeout=60,
            stdout=subprocess.DEVNULL,
        )

    setup("install")
    guide = prefix / "share/biosphere/walkthroughs.md"
    assert digest(guide) == digest(ROOT / "docs/walkthroughs.md")
    blocks = re.findall(r"^`{3}sh\n(.*?)^`{3}$", guide.read_text(), re.DOTALL | re.MULTILINE)
    assert len(blocks) == 6
    p = subprocess.run(
        ["/bin/sh", "-eu"],
        input="\n".join(blocks),
        cwd=home,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert p.returncode == 0, (p.stdout[-500:], p.stderr[-1600:])
    (work,) = home.glob("first-run.*")
    assert digest(guide) in p.stdout and digest(prefix / "biosphere-package.json") in p.stdout
    validate(work, prefix)
    result = {
        "schema": "biosphere.walkthrough-rehearsal.v1",
        "mode": "automated",
        "package_sha256": digest(prefix / "biosphere-package.json"),
        "guide_sha256": digest(guide),
        "build": read(prefix / "biosphere-package.json")["build"],
        "blocks": len(blocks),
        "starter": [5, 4],
        "adapter": [1, 4, 9],
        "recovered_attempts": 4,
        "restored_grids": 20,
        "population_counts": 17,
    }
    setup("remove")
    assert not prefix.exists() and (work / "archive/history.json").exists()
    print(json.dumps(result, indent=2))
