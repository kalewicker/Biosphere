"""SYS15. Stop H2 at capacity, interrupt its expanded child and recover from the last commit."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from storage_pressure import ROOT, fill, isolated_volume, report, require, run


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence(root):
    return {p.relative_to(root): sha(p) for p in (root / "runs").rglob("*") if p.is_file()}


def output(root):
    (path,) = root.glob("runs/*/attempts/1/output")
    return path


def fail(folder, volume, image_mib, args, mode, failed):
    env = dict(os.environ, SYS15_FAULT=mode, SYS15_CONTROL=str(folder))
    written = 0
    with subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            if mode == "volume":
                deadline = time.monotonic() + 15
                while not (folder / "ready").exists():
                    require(proc.poll() is None and time.monotonic() < deadline, "writer not ready")
                    time.sleep(0.01)
                written = fill(volume, image_mib)
                (folder / "continue").touch()
            _, stderr = proc.communicate(timeout=40)
            deferred = proc.returncode == 2
            if deferred:
                require(
                    mode == "volume" and b"biosphere reindex" in stderr,
                    f"unexpected coordinator error: {stderr[-512:]!r}",
                )
            else:
                require(proc.returncode == 1, f"{mode}: {proc.returncode}, {stderr[-512:]!r}")
            # Read the immutable terminal record before removing the filler.
            outcome = output(failed).parent / "outcome.json"
            sealed = json.loads(outcome.read_bytes())
            require(
                sealed["state"] == "failed"
                and sealed["reason"]
                == ("worker_signal" if mode == "kill" else "storage_exhausted"),
                f"missing terminal failure: {sealed}",
            )
            marker = json.loads((output(failed) / "4.manifest.json").read_bytes())
            require(sha(output(failed) / "4.hg") == marker["sha256"], "lost previous state")
        finally:
            if mode == "volume":
                (folder / "continue").touch()
                (volume / "filler").unlink(missing_ok=True)
    return written, deferred


def exercise(folder, volume, binary, backend, filesystem=None, image_mib=None):
    cli = binary / "biosphere"
    fault = folder / "biosphere"
    suffix = "" if backend == "cpu" else "-" + backend
    name = "biosphere-hypergraph" + suffix
    shutil.copy2(cli, fault)
    shutil.copy2(binary / ("resource-writer-" + backend), folder / name)
    original = (
        (ROOT / "examples/growth.yaml").read_text().replace("backend: cpu", "backend: " + backend)
    )
    recipe = folder / "growth.yaml"
    recipe.write_text(original)
    parent = volume / "capped"
    run(cli, "run", recipe, parent, expected=1)
    capped = report(parent)
    (trace,) = capped["hypergraph"]
    counts = [1, 2, 4, 8, 16]
    require(
        trace["backend"] == backend
        and trace["stop_reason"] == "edge_capacity"
        and trace["live_counts"] == counts
        and capped["stopped"] == 1
        and not (output(parent) / "5.hg").exists(),
        "partial or missing cap stop",
    )
    initial = evidence(parent)
    recipe.write_text(original.replace("edge_cap: 20", "edge_cap: 40"))
    control = folder / "uninterrupted"
    run(cli, "run", recipe, control)
    reference = report(control)
    final = sha(output(control) / "5.hg")
    births = reference["checkpoints"][-1]["birth_sha256"]
    require(reference["hypergraph"][0]["live_counts"] == counts + [32], "control failed")
    cases = []
    for mode in ["kill", "file_limit", "volume"] if filesystem else ["kill", "file_limit"]:
        failed = volume / (mode + "-expanded")
        args = [fault, "restore", parent, "latest", failed, "--edge-cap", "40"]
        written, deferred = fail(folder, volume, image_mib, args, mode, failed)
        out = output(failed)
        original_evidence = evidence(failed)
        require(not list(failed.rglob("terminal.reserve")), "unreleased terminal reserve")
        require(
            sha(out / "5.hg") == final and not (out / "5.manifest.json").exists(),
            "expected an uncommitted final payload",
        )
        require(sha(out / "4.hg") == sha(output(parent) / "4.hg"), "changed predecessor")
        run(cli, "reindex", failed, expected=1)
        failed_doc = report(failed)
        (attempt,) = failed_doc["attempts"]
        expected = (
            ("worker_signal", signal.SIGKILL) if mode == "kill" else ("storage_exhausted", 74)
        )
        require(
            (attempt["reason"], attempt["code"]) == expected
            and not attempt["selected"]
            and attempt["state"] == "failed"
            and not attempt["observation_gap"]["valid"],
            str(attempt),
        )
        require(failed_doc["sample_streams"][0]["values"] == counts, "uncommitted sample indexed")
        with closing(sqlite3.connect(failed / "catalog.sqlite")) as db:
            require(
                db.execute("SELECT batch FROM checkpoints").fetchall() == [(4,)], "wrong catalog"
            )
        child = volume / (mode + "-recovered")
        run(cli, "restore", failed, "latest", child)
        log = report(child)
        (stream,) = log["sample_streams"]
        require(
            log["restore"]["tick"] == 4
            and log["restore"]["parent"] == failed_doc["campaign_id"]
            and log["backend"] == backend
            and log["completed"] == 1
            and stream["inherited"] == 4
            and stream["values"] == counts + [32]
            and sha(output(child) / "5.hg") == final
            and log["checkpoints"][-1]["birth_sha256"] == births,
            "recovery mismatch",
        )
        require(
            evidence(parent) == initial and evidence(failed) == original_evidence, "changed attempt"
        )
        require(
            log["attempts"][0]["writer"]["payload_bytes"]
            == sum(p.stat().st_size for p in output(child).glob("*.hg")),
            "payload includes metadata",
        )
        cases.append(
            {
                "fault": {"volume": "ENOSPC", "file_limit": "EFBIG", "kill": "SIGKILL"}[mode],
                "filler_bytes": written,
                "publication_deferred": deferred,
                "reason": attempt["reason"],
                "selected": attempt["selected"],
                "recovered_batch": log["restore"]["tick"],
                "samples": stream["values"],
                "final_sha256": sha(output(child) / "5.hg"),
                "birth_sha256": log["checkpoints"][-1]["birth_sha256"],
            }
        )
    return {
        "schema": "resource-envelope.v1",
        "backend": backend,
        "device": capped["placement"]["device"],
        "filesystem": filesystem,
        "image_mib": image_mib,
        "worker_sha256": sha(binary / name),
        "test_worker_sha256": sha(folder / name),
        "parent_cap": 20,
        "child_cap": 40,
        "parent_counts": trace["live_counts"],
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("backend", choices=["cpu", "metal", "cuda", "rocm"])
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--filesystem", choices=["HFS+", "APFS"])
    args = parser.parse_args()
    os.environ.pop("BIOSPHERE_WRITER_POLICY", None)
    if args.filesystem:
        with isolated_volume(args.filesystem) as (folder, volume, size):
            result = exercise(
                folder, volume, args.binary.resolve(), args.backend, args.filesystem, size
            )
    else:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            result = exercise(folder, folder, args.binary.resolve(), args.backend)
    args.receipt.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(args.backend, args.filesystem, [case["fault"] for case in result["cases"]])


if __name__ == "__main__":
    main()
