#!/usr/bin/env python3
"""Build a tracked source snapshot, test it and publish a verified installation."""

import argparse
import fcntl
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = "biosphere-install.json"
FORMAT = "biosphere.clean.v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def inventory(root):
    """Include directories and executable bits. Never follow an installed link."""
    require(root.is_dir() and not root.is_symlink(), "expected a real directory")
    files = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        require(not path.is_symlink(), f"unexpected symbolic link: {name}")
        if name == RECEIPT:
            continue
        if path.is_dir():
            files[name] = "directory"
        else:
            require(path.is_file(), f"unexpected special file: {name}")
            files[name] = [
                path.stat().st_mode & 0o111,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            ]
    return files


def snapshot(target):
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).split(b"\0")
    for raw in names:
        if raw:
            name = os.fsdecode(raw)
            path = ROOT / name
            require(path.is_file() and not path.is_symlink(), f"missing or linked source: {name}")
            copy = target / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
    require((target / "scripts/clean.py").is_file(), "clean script must be tracked")
    return fingerprint(inventory(target))


def read_receipt(folder, preset):
    path = folder / RECEIPT
    require(
        not folder.is_symlink() and path.is_file() and not path.is_symlink(),
        f"unmanaged installation: {folder}",
    )
    receipt = json.loads(path.read_bytes())
    require(
        receipt["format"] == FORMAT
        and receipt["preset"] == preset
        and receipt["files"] == inventory(folder),
        f"installation changed: {folder}",
    )
    return receipt


def evidence(cli, examples):
    """Use the public CLI in a new home with no checkout imports or campaign history."""
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        (cwd / "python3").symlink_to(sys.executable)
        env = {"HOME": tmp, "PATH": os.pathsep.join([tmp, os.defpath]), "TMPDIR": tmp}

        def call(*args):
            return subprocess.check_output([cli, *args], cwd=cwd, env=env, timeout=120)

        version = call("version").decode().strip()
        call("run", examples / "life.yaml", "life")
        summary = json.loads((cwd / "life/reports/summary.json").read_bytes())
        require([r["value"] for r in summary["runs"]] == [5, 4], "Life control failed")
        states = {}
        for run in summary["runs"]:
            path = cwd / "life" / run["source"] / "output/evidence.json"
            states[run["treatment"]] = json.loads(path.read_bytes())["sha256"]
        results = {"version": version, "life": states}
        for action in ("assembler", "autopsy", "combination", "chemistry"):
            summary = json.loads(call("project", action, "--export", action + ".json"))
            require(summary.get("passed", True), f"failed benchmark: {action}")
            results[action] = summary["digest"]
        return results


def verify(folder, preset):
    receipt = read_receipt(folder, preset)
    actual = evidence(folder / "bin/biosphere", folder / "share/biosphere/examples")
    require(actual == receipt["evidence"], "installed replay differs from build")
    print("Verified", folder, "evidence", fingerprint(actual), flush=True)


def publish(stage, destination, preset):
    # Both paths are on the same volume. Only a previously verified tree may move.
    if destination.exists() or destination.is_symlink():
        read_receipt(destination, preset)
        backup = stage.parent / "prior"
        destination.rename(backup)
        try:
            stage.rename(destination)
        except BaseException:
            backup.rename(destination)
            raise
    else:
        stage.rename(destination)


def clean(args, dist, destination):
    if destination.exists() or destination.is_symlink():
        read_receipt(destination, args.preset)
    with (
        tempfile.TemporaryDirectory(prefix="biosphere-") as tmp,
        tempfile.TemporaryDirectory(dir=dist, prefix=".stage-") as stage,
    ):
        source = Path(tmp) / "source"
        build = Path(tmp) / "build"
        installed = Path(stage) / "install"
        source_id = snapshot(source)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        tools = Path(tmp) / "tools"
        tools.mkdir()
        (tools / "python3").symlink_to(sys.executable)
        env["PATH"] = str(tools) + os.pathsep + env["PATH"]
        for key in ("DESTDIR", "PYTHONOPTIMIZE", "PYTHONPATH", "CMAKE_INSTALL_MODE"):
            env.pop(key, None)

        def run(*cmd, capture=False):
            print("+", *cmd, flush=True)
            return subprocess.run(
                cmd, cwd=source, env=env, check=True, stdout=subprocess.PIPE if capture else None
            ).stdout

        options = [f"-DPython3_EXECUTABLE={sys.executable}", "-DBUILD_TESTING=ON"]
        if args.archives:
            options.append(f"-DBIOSPHERE_ARCHIVES={args.archives.resolve()}")
        if args.arch:
            lang = {"linux-cuda": "CUDA", "linux-rocm": "HIP"}[args.preset]
            options.append(f"-DCMAKE_{lang}_ARCHITECTURES={args.arch}")
        run("cmake", "--preset", args.preset, "-B", build, *options)
        run("cmake", "--build", build, "--parallel", str(args.jobs))
        tests = ["ctest", "--test-dir", build]
        catalog = json.loads(run(*tests, "--show-only=json-v1", capture=True))
        expected = sorted(test["name"] for test in catalog["tests"])
        require(
            {"contracts", "release_e13_cpu", "chemistry"} <= set(expected),
            "missing integration tests",
        )
        junit = build / "tests.xml"
        run(
            *tests,
            "--parallel",
            str(args.jobs),
            "--no-tests=error",
            "--output-on-failure",
            "--output-junit",
            junit,
        )
        cases = ET.parse(junit).findall(".//testcase")
        require(
            sorted(case.get("name") for case in cases) == expected
            and all(case.get("status") == "run" and case.find("skipped") is None for case in cases),
            "test roster incomplete",
        )
        baseline = evidence(build / "biosphere", source / "examples")
        run("cmake", "--install", build, "--prefix", installed)
        relocated = installed.rename(Path(stage) / "relocated install")
        receipt = {
            "format": FORMAT,
            "preset": args.preset,
            "source_sha256": source_id,
            "toolchain": json.loads((build / "build-info.json").read_bytes()),
            "python": platform.python_version(),
            "architectures": args.arch,
            "dependencies": "local archives" if args.archives else "pinned downloads",
            "tests": expected,
            "evidence": baseline,
            "files": inventory(relocated),
        }
        (relocated / RECEIPT).write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
        verify(relocated, args.preset)
        publish(relocated, destination, args.preset)
        print("Installed", destination, "source", source_id, flush=True)


def main():
    require(sys.version_info >= (3, 10) and __debug__, "use Python 3.10+ with assertions enabled")
    presets = json.loads((ROOT / "CMakePresets.json").read_bytes())["configurePresets"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "preset", nargs="?", default="cpu-release", choices=[p["name"] for p in presets]
    )
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument(
        "--archives", type=Path, help="use only local pinned JSON and YAML archives"
    )
    parser.add_argument("--arch", help="CUDA or HIP architecture list")
    parser.add_argument(
        "--verify", action="store_true", help="replay an existing install without building"
    )
    args = parser.parse_args()
    require(args.jobs > 0, "jobs must be positive")
    if not args.verify:
        require(
            bool(args.arch) == (args.preset in ("linux-cuda", "linux-rocm")),
            "supply --arch only for linux-cuda or linux-rocm",
        )
    dist = ROOT / "dist"
    require(not dist.is_symlink(), "dist must not be a symlink")
    dist.mkdir(exist_ok=True)
    destination = dist / args.preset
    fd = os.open(dist, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.verify:
            verify(destination, args.preset)
        else:
            clean(args, dist, destination)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
