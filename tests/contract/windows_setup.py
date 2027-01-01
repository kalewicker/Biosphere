"""Exercise selective installation, diagnostics, worker data and managed removal."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import windows_setup as setup


def run(*args, reject=False):
    result = subprocess.run(args, check=False, timeout=120, capture_output=True)
    if (result.returncode != 0) != reject:
        raise AssertionError(
            (args, result.returncode, result.stdout[-1000:], result.stderr[-1000:])
        )
    return result.stdout + result.stderr


def diagnose(prefix, output, components):
    doctor = [sys.executable, "-I", "-B", prefix / "bin/biosphere-doctor.py"]
    report = json.loads(run(*doctor, "--life", output))
    assert report["life"] == {"torus": 5, "wall": 4}
    assert set(report["components"]) == components
    assert set(report["cpu_preflight"]) == components & set(setup.EXAMPLES)
    assert (prefix / "bin/biosphere-field.exe").exists() == ("field" in components)
    assert (prefix / "bin/biosphere-analyze.cmd").exists() == ("analysis" in components)
    if os.name == "nt":
        cli = prefix / "bin/biosphere.exe"
        live = prefix / "share/biosphere/examples/live"
        campaign = output.parent / (output.name + " live")
        engine = live / "stateful.py"
        os.environ["BIOSPHERE_PYTHON"] = "python.exe"
        args = [cli, "run", live / "stateful.yaml", campaign, "--engine", engine]
        assert b"BIOSPHERE_PYTHON" in run(*args, reject=True)
        os.environ["BIOSPHERE_PYTHON"] = sys.executable
        campaign = campaign.with_name(campaign.name + " valid")
        run(cli, "run", live / "stateful.yaml", campaign, "--engine", engine)
        rows = json.loads(run(cli, "progress", campaign))["attempts"]
        assert rows[0]["sealed"] and rows[0]["progress"]["latest"]["tick"] == 20
        os.environ["BIOSPHERE_PYTHON"] = str(cli)
        assert b"engine binary changed" in run(
            cli, "resume", campaign, "--engine", engine, reject=True
        )
        os.environ["BIOSPHERE_PYTHON"] = sys.executable
    run(*doctor, "--life", output, reject=True)
    recipe = prefix / "share/biosphere/examples/life.yaml"
    raw = recipe.read_bytes()
    recipe.write_bytes(raw + b" ")
    assert b"modified component" in run(*doctor, reject=True)
    recipe.write_bytes(raw)
    run(*doctor)


def sample(prefix, build):
    run("cmake", "-S", prefix / "sample", "-B", build)
    run("cmake", "--build", build, "--config", "Release")
    run("ctest", "--test-dir", build, "-C", "Release", "--no-tests=error", "--output-on-failure")


def windows(root, installer):
    flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    for kind in ("custom", "full"):
        prefix = root / f"Biosphere {kind}"
        command = [installer, *flags, f"/DIR={prefix}", f"/TYPE={kind}"]
        if kind == "custom":
            command.append("/COMPONENTS=core,life,neural")
            selected = {"core", "life", "neural"}
        else:
            selected = {"core", *setup.ENGINES, "analysis"}
        run(*command)
        try:
            run(*command, reject=True)
            output = root / f"saved results {kind}"
            diagnose(prefix, output, selected)
            if kind == "full":
                receipt = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "windows-cpu.json"
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        ROOT / "benchmarks/qualification.py",
                        "windows-installed",
                        prefix,
                        receipt,
                    ],
                    check=True,
                    timeout=360,
                )
                sample(prefix, root / "observer build")
                for name, folder in (
                    ("worker_transfer", "worker-frames"),
                    ("analysis_transfer", "detached"),
                ):
                    args = ["verify"] if name == "worker_transfer" else []
                    run(
                        sys.executable,
                        "-I",
                        "-B",
                        ROOT / f"tests/contract/{name}.py",
                        *args,
                        prefix,
                        ROOT / folder,
                    )
            marker = prefix / "unmanaged.txt"
            marker.write_bytes(b"preserve")
            runs = json.loads((output / "reports/summary.json").read_bytes())["runs"]
            checkpoint = output / runs[0]["source"] / "output/48.life"
            saved = checkpoint.read_bytes()
        finally:
            run(prefix / "unins000.exe", *flags)
        deadline = time.monotonic() + 20
        while list(prefix.glob("unins*")) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert [p for p in prefix.rglob("*") if p.is_file()] == [marker]
        assert marker.read_bytes() == b"preserve" and checkpoint.read_bytes() == saved


def staging(root, local):
    # Exercise the installer generator with local CPU executables on POSIX.
    workers = root / "workers"
    shutil.copytree(local, workers)
    for path in (workers / "bin").iterdir():
        path.rename(path.with_suffix(".exe"))
    sdk = root / "sdk"
    for name in setup.ANALYSIS:
        path = sdk / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"inventory fixture")
    stage = root / "stage"
    setup.prepare(workers, sdk, stage)
    prefix = stage / "payload"
    for path in (prefix / "bin").glob("*.exe"):
        path.chmod(0o755)
    # POSIX placement resolves siblings without an executable suffix.
    (prefix / "bin/biosphere-life").symlink_to("biosphere-life.exe")
    selected = {"core", *setup.ENGINES, "analysis"}
    (prefix / "components.ini").write_text("[Biosphere]\nselected=" + ",".join(sorted(selected)))
    diagnose(prefix, root / "local results", selected)
    sample(prefix, root / "observer build")
    (workers / "private.txt").touch()
    try:
        setup.prepare(workers, sdk, root / "bad")
    except ValueError as error:
        assert "inventory" in str(error)
    else:
        raise AssertionError("unexpected package file accepted")


with tempfile.TemporaryDirectory() as folder:
    if os.name == "nt":
        windows(Path(folder), Path(sys.argv[1]).resolve())
    else:
        staging(Path(folder), Path(sys.argv[1]).resolve())
