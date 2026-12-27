"""Run the real ENOSPC test on a fresh, size-limited macOS disk image only."""

import argparse
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIB = 1 << 20


def require(test, reason):
    if not test:
        raise RuntimeError(reason)


def run(*args, expected=0):
    proc = subprocess.run(args, check=False, capture_output=True, text=True, timeout=60)
    require(proc.returncode == expected, proc.stderr)
    return proc.stdout


def fill(volume, image_mib=64):
    require(
        image_mib in (64, 256)
        and volume.is_mount()
        and volume.stat().st_dev != volume.parent.stat().st_dev
        and 0 < shutil.disk_usage(volume).total <= image_mib * MIB,
        "refusing to fill a non-isolated volume",
    )
    with (volume / "filler").open("xb", buffering=0) as stream:
        require(os.fstat(stream.fileno()).st_dev == volume.stat().st_dev, "wrong filesystem")
        for chunk in (MIB, 4096, 1):
            data = b"x" * chunk
            while stream.tell() < (image_mib + 1) * MIB:
                try:
                    require(stream.write(data) > 0, "zero-byte write")
                except OSError as exc:
                    if exc.errno != errno.ENOSPC:
                        raise
                    break
            else:
                raise RuntimeError("exceeded disk image size without ENOSPC")
        return stream.tell()


def report(root):
    return json.loads((root / "reports/summary.json").read_bytes())


def exercise(folder, volume, binary, profile, filename, step, endpoint):
    folder = folder / profile
    folder.mkdir()
    cli = binary / "biosphere"
    recipe = ROOT / "examples" / filename
    if profile == "hypergraph":
        expanded = folder / filename
        expanded.write_text(recipe.read_text().replace("edge_cap: 20", "edge_cap: 40"))
        recipe = expanded
    fault = folder / "biosphere"
    shutil.copy2(cli, fault)
    shutil.copy2(binary / "e03-writer", folder / ("biosphere-" + profile))
    source = volume / (profile + "-source")
    env = dict(os.environ, E03_STEP=str(step), E03_PHASE="volume", E03_CONTROL=str(folder))
    env.pop("BIOSPHERE_WRITER_POLICY", None)
    with subprocess.Popen(
        [fault, "run", recipe, source], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        try:
            deadline = time.monotonic() + 10
            while not (folder / "ready").exists():
                require(
                    proc.poll() is None and time.monotonic() < deadline,
                    "worker failed to reach checkpoint",
                )
                time.sleep(0.01)
            written = fill(volume)
        finally:
            (folder / "continue").touch()
        _, err = proc.communicate(timeout=35)
        require(proc.returncode == 1, err.decode(errors="replace"))
    outcome = next(source.glob("runs/*/attempts/1/outcome.json"))
    original = outcome.read_bytes()
    result = json.loads(original)
    require(result["reason"] == "storage_exhausted" and result["state"] == "failed", str(result))
    require(not list(source.rglob("terminal.reserve")), "terminal reserve still held")
    (volume / "filler").unlink()
    run(cli, "reindex", source, expected=1)
    failed = report(source)
    require(
        failed["failed"] == 1
        and failed["completed"] == 0
        and not failed["attempts"][0]["observation_gap"]["valid"],
        "lost failure or gap",
    )
    if profile == "life":
        require(failed["pending"] == 1, "second treatment consumed on full disk")
        resumed = subprocess.run(
            [fault, "resume", source],
            env=dict(env, E03_PHASE="clean"),
            check=False,
            capture_output=True,
            timeout=30,
        )
        require(
            resumed.returncode == 1 and report(source)["completed"] == 1,
            "failed to resume untouched job",
        )
    child = volume / (profile + "-child")
    run(cli, "restore", source, "latest", child)
    control = folder / "control"
    run(cli, "run", recipe, control)
    restored = report(child)
    require(
        restored["restore"]["tick"] == step and outcome.read_bytes() == original,
        "changed parent or generation",
    )
    key = {"life": "counts", "field": "centers", "hypergraph": "live_counts"}[profile]
    oracle = report(control)
    hashes = []
    for actual, expected, a, b in zip(
        restored[profile], oracle[profile], restored["attempts"], oracle["attempts"], strict=True
    ):
        require(actual[key] == expected[key][step:], "wrong suffix")
        final = (child / a["path"] / "output" / endpoint).read_bytes()
        require(
            final == (control / b["path"] / "output" / endpoint).read_bytes(), "endpoint mismatch"
        )
        hashes.append(hashlib.sha256(final).hexdigest())
    return {
        "filesystem": "HFS+",
        "image_mib": 64,
        "filler_bytes": written,
        "fault": "ENOSPC",
        "worker_reason": result["reason"],
        "failed_attempts": failed["failed_attempts"],
        "selected": failed["attempts"][0]["selected"],
        "profile": profile,
        "recovered_step": step,
        "suffix_samples_per_run": len(restored[profile][0][key]),
        "pending_at_exhaustion": failed["pending"],
        "final_sha256": hashes,
        "worker_sha256": hashlib.sha256((binary / "e03-writer").read_bytes()).hexdigest(),
    }


@contextmanager
def isolated_volume(filesystem="HFS+"):
    require(filesystem in ("HFS+", "APFS"), "unknown pressure filesystem")
    image_mib = 64 if filesystem == "HFS+" else 256
    require(sys.platform == "darwin", "requires macOS hdiutil")
    with tempfile.TemporaryDirectory(prefix="biosphere-pressure-") as tmp:
        folder = Path(tmp).resolve()
        image = folder / "pressure.dmg"
        volume = folder / "volume"
        require(shutil.disk_usage(folder).free > 512 * MIB, "insufficient space for isolated image")
        run(
            "hdiutil",
            "create",
            "-size",
            f"{image_mib}m",
            "-type",
            "UDIF",
            "-fs",
            filesystem,
            "-volname",
            "BiospherePressure",
            image,
        )
        run("hdiutil", "attach", "-nobrowse", "-noautoopen", "-mountpoint", volume, image)
        try:
            yield folder, volume, image_mib
        finally:
            run("hdiutil", "detach", volume)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    with isolated_volume() as (folder, volume, _):
        receipt = {
            "cases": [
                exercise(folder, volume, args.binary.resolve(), *case)
                for case in [
                    ("field", "gray-scott.yaml", 4, "16.field"),
                    ("life", "life.yaml", 12, "48.life"),
                    ("hypergraph", "growth.yaml", 2, "5.hg"),
                ]
            ]
        }
    args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
