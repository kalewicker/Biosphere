"""SYS28. Rehearse the installed guide without the checkout on the user's PATH."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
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


def review(work, prefix, home, env):
    recorder = prefix / "share/biosphere/first_use.py"
    sheet = home / "session.json"

    def run(*args, code=0):
        result = subprocess.run(
            [sys.executable, "-I", "-B", recorder, *args],
            env=env,
            cwd=home,
            check=False,
            timeout=15,
            capture_output=True,
            text=True,
        )
        assert result.returncode == code, (result.stdout, result.stderr)
        assert str(home) not in result.stdout
        return json.loads(result.stdout) if result.stdout else None

    # Exercise the manifest-free archive path on a separate copy.
    archive = home / "package.tar.gz"
    unpacked = home / "tar application"
    with tarfile.open(archive, "w:gz") as bundle:
        for name in (
            "bin/biosphere",
            "share/biosphere/walkthroughs.md",
            "share/biosphere/first_use.py",
        ):
            bundle.add(prefix / name, arcname="application/" + name)
            (unpacked / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prefix / name, unpacked / name)
    installed = recorder
    recorder = unpacked / "share/biosphere/first_use.py"
    tar_sheet = home / "tar-session.json"
    run("--archive", archive, "begin", "automated", tar_sheet)
    assert read(tar_sheet)["installation"]["package_sha256"] == digest(archive)
    (unpacked / "share/biosphere/walkthroughs.md").write_text("changed")
    run("--archive", archive, "check", tar_sheet, work, code=2)
    recorder = installed

    run("begin", "automated", sheet)
    run("begin", "automated", sheet, code=2)
    data = read(sheet)
    data["queued_seconds"] = 5
    for row in data["tasks"].values():
        row.update(outcome="unaided", seconds=10)
    data["tasks"]["sdk"].update(outcome="assisted", help=True)

    def check(code=0):
        sheet.write_text(json.dumps(data))
        return run("check", sheet, work, code=code)

    report = check()
    assert report["mode"] == "automated"
    assert {r["verification"] for r in report["tasks"].values()} == {"verified"}
    assert report["tasks"]["sdk"]["outcome"] == "assisted"
    for task, name in (
        ("starter", "queued.json"),
        ("adapter", "adapter"),
        ("recovery", "original-reports/summary.md"),
        ("recovery", next(work.glob("child/runs/*/attempts/1/output/48.life")).relative_to(work)),
        ("sdk", "count/contract.xml"),
        ("sdk", "counts.json"),
    ):
        file = work / name
        saved = file.read_bytes()
        file.write_text("invalid")
        failed = check(1)
        assert [k for k, v in failed["tasks"].items() if v["verification"] == "unverified"] == [
            task
        ]
        file.write_bytes(saved)
    data["tasks"]["sdk"].update(help=False)
    check(2)
    data["tasks"]["sdk"].update(outcome="failed", difficulty="installation")
    data["tasks"]["adapter"].update(outcome="unstarted", seconds=None)
    retained = check()["tasks"]
    assert retained["sdk"]["outcome"] == "failed" and retained["adapter"]["outcome"] == "unstarted"
    data["queued_seconds"] = 11
    check(2)
    data["queued_seconds"] = 5
    data["tasks"]["sdk"]["notes"] = "private text"
    check(2)
    del data["tasks"]["sdk"]
    check(2)
    return {
        "recorder_sha256": digest(installed),
        "synthetic_outcomes": True,
        "verified_tasks": sorted(report["tasks"]),
        "retained_noncompletions": [retained[name]["outcome"] for name in ("sdk", "adapter")],
    }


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
    review_checks = review(work, prefix, home, env)
    result = {
        "review_checks": review_checks,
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
