"""Exercise a fresh CPack archive without using binaries from the build tree."""

import argparse
import hashlib
import json
import platform
import resource
import signal
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from e13_verify import HISTORY, NS, check_clock, verify


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sha.update(chunk)
    return sha.hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def limit():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (128, 128))


def records(root):
    return {
        p.relative_to(root): digest(p)
        for p in root.rglob("*")
        if p.is_file() and p.relative_to(root).parts[0] in ("runs", "study.yaml", "study.lock.json")
    }


def reports(root):
    return [(root / "reports" / name).read_bytes() for name in ("summary.json", "summary.md")]


def check_catalog(db):
    with closing(sqlite3.connect(db)) as conn:
        require(
            conn.execute("pragma integrity_check").fetchall() == [("ok",)]
            and conn.execute(
                "select seed,selected,value from runs join attempts using(run_id) order by seed,ordinal"
            ).fetchall()
            == [(1, 1, 1), (2, 0, None), (2, 1, 4), (3, 1, 9)],
            "catalog mismatch",
        )


def mixed(run, cli, examples, home, args, receipt):
    backends = list(dict.fromkeys(["cpu", args.backend]))
    stats = {
        "cycles": 0,
        "campaigns": 0,
        "requested_seconds": args.mixed_seconds,
        "backends": backends,
    }
    receipt["mixed"] = stats
    reference = {}
    start = time.monotonic_ns()

    previous = None

    def log_cycle(elapsed):
        nonlocal previous
        row = {
            "phase": "mixed",
            "elapsed_ns": elapsed,
            "wall_ns": time.time_ns(),
            "cycle": stats["cycles"],
        }
        if reference:
            fingerprint = hashlib.sha256(
                json.dumps(list(reference.values()), sort_keys=True).encode()
            ).hexdigest()
            receipt["mixed_frames_sha256"] = row["frames_sha256"] = fingerprint
        with args.journal.open("a") as stream:
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")

        check_clock(row, previous, 60 * NS * 6 * len(backends))
        previous = row

    log_cycle(0)
    while True:
        for backend in backends:
            for engine, recipe in (
                ("life", "life"),
                ("field", "gray-scott"),
                ("hypergraph", "hypergraph"),
            ):
                receipt["stage"] = f"mixed {backend} {engine}"
                with tempfile.TemporaryDirectory(dir=home) as folder:
                    root = Path(folder) / "campaign"
                    study = Path(folder) / "study.yaml"
                    text = (examples / f"{recipe}.yaml").read_text()
                    study.write_text(text.replace("backend: cpu", f"backend: {backend}"))
                    run(cli, "run", study, root)
                    saved = reports(root)
                    doc = json.loads(saved[0])
                    rows = doc[engine]
                    values = [r["value"] for r in doc["runs"]]
                    require(
                        len(rows) == len(values) == doc["completed"]
                        and not doc["failed_attempts"]
                        and doc["placement"]["policy"] == "require"
                        and doc["placement"]["backend"] == backend
                        and all(r["backend"] == backend and r["sha256"] for r in rows),
                        "mixed placement mismatch",
                    )
                    if engine == "field":
                        center = 0.005149519070982933
                        require(
                            len(values) == 1 and abs(values[0] - center) <= 2e-6 + 2e-5 * center,
                            "F1 endpoint mismatch",
                        )
                    else:
                        require(
                            values == ([5, 4] if engine == "life" else [2]),
                            "mixed endpoint mismatch",
                        )
                    hashes = [r["sha256"] for r in rows]
                    require(
                        hashes == reference.setdefault((backend, engine), hashes),
                        "mixed replay drift",
                    )
                    run(cli, "reindex", root)
                    require(reports(root) == saved, "mixed report drift")
                    stats["campaigns"] += 1
        stats["cycles"] += 1
        elapsed = time.monotonic_ns() - start
        log_cycle(elapsed)
        stats["seconds"] = elapsed / NS
        if stats["seconds"] >= args.mixed_seconds:
            return


def exercise(args, tmp, receipt):
    receipt["stage"] = "package"
    subprocess.run(["cpack", "-G", "TGZ", "-B", tmp], cwd=args.build, check=True, timeout=90)
    (archive,) = tmp.glob("Biosphere-*.tar.gz")
    receipt["archive_sha256"] = digest(archive)
    stage = tmp / "stage"
    stage.mkdir()
    subprocess.run(["cmake", "-E", "tar", "xzf", archive], cwd=stage, check=True, timeout=60)
    (package,) = stage.iterdir()
    prefix = package.rename(tmp / "Fresh install")
    receipt["build"] = json.loads((args.build / "build-info.json").read_bytes())
    payload = {
        p.relative_to(prefix).as_posix(): digest(p) for p in prefix.rglob("*") if p.is_file()
    }
    receipt["payload_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()
    cli = prefix / "bin/biosphere"
    worker = (
        prefix / "bin" / ("biosphere-life" + ("" if args.backend == "cpu" else "-" + args.backend))
    )
    examples = prefix / "share/biosphere/examples"
    home = tmp / "home"
    home.mkdir()

    def run(*cmd, pressure=False, timeout=60):
        p = subprocess.run(
            cmd,
            check=False,
            cwd=home,
            env={"PATH": "/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(home)},
            capture_output=True,
            text=True,
            timeout=timeout,
            preexec_fn=limit if pressure else None,
        )
        require(
            p.returncode == (2 if pressure else 0),
            f"{cmd[0]} {cmd[1]} exited {p.returncode}: {p.stderr}",
        )
        return p.stderr if pressure else p.stdout

    receipt["stage"] = "installation"
    receipt["version"] = run(cli, "version").strip()
    receipt["worker_sha256"] = digest(worker)
    recipe = examples / "life.yaml"
    study = home / "study.yaml"
    study.write_text(recipe.read_text().replace("backend: cpu", f"backend: {args.backend}"))
    run(cli, "plan", study, "--dry-run")
    receipt["stage"] = "publication pressure"
    failed = home / "short"
    message = run(cli, "run", study, failed, pressure=True)
    require(
        "cannot publish" in message
        and "study.yaml" in message
        and not any(failed.rglob("study.yaml*")),
        message,
    )
    receipt["stage"] = "restart"
    parent, child = home / "parent", home / "child"
    run(cli, "run", study, parent)
    original = records(parent)
    run(cli, "restore", parent, "12", child)
    before, after = (json.loads(reports(root)[0]) for root in (parent, child))
    require(
        [r["value"] for r in before["runs"]] == [5, 4]
        and after["restore"]["parent"] == before["campaign_id"],
        "wrong endpoints or parent",
    )
    for a, b in zip(before["life"], after["life"], strict=True):
        require(
            a["backend"] == b["backend"] == args.backend
            and a["counts"][12:] == b["counts"]
            and len(b["counts"]) == 37
            and b["sha256"] == {str(i): a["sha256"][str(i)] for i in range(12, 49, 4)},
            "restore mismatch",
        )
    require(len(after["life"]) == 2 and original == records(parent), "parent changed")
    receipt["restored_frames"] = 20
    receipt["stage"] = "history"
    source = parent
    if args.backend != "cpu":
        source = home / "reference"
        run(cli, "run", recipe, source)
    history = home / "history"
    run(cli, "sdk", "migrate", source, history)
    receipt["stage"] = "catalog pressure"
    crash = home / "crash"
    engine = prefix / "libexec/biosphere/seed-square"
    run(cli, "run", examples / "study.yaml", crash, "--engine", engine)
    engine.unlink()
    original, saved = records(crash), reports(crash)
    result = json.loads(saved[0])
    require(
        result["attempts"][1]["code"] == signal.SIGKILL and result["failed_attempts"] == 1,
        "expected exactly one killed attempt",
    )
    error = run(cli, "reindex", crash, pressure=True)
    require(
        ("disk" in error.lower() or "i/o" in error.lower())
        and "biosphere reindex" in error
        and reports(crash) == saved
        and records(crash) == original,
        error,
    )
    db = crash / "catalog.sqlite"
    check_catalog(db)
    for p in crash.glob("catalog.sqlite*"):
        p.unlink()
    for p in (crash / "reports").iterdir():
        p.unlink()
    run(cli, "reindex", crash)
    require(reports(crash) == saved and records(crash) == original, "rebuild changed evidence")
    check_catalog(db)
    receipt["reconciled_attempts"] = 4
    receipt["file_limit_bytes"] = 128
    receipt["stage"] = "endurance"
    metrics = json.loads(
        run(
            worker,
            "--endurance",
            args.backend,
            str(args.seconds),
            args.journal,
            timeout=args.seconds + 120,
        )
    )
    receipt["endurance"] = metrics
    require(
        metrics["backend"] == args.backend
        and metrics["seconds"] >= args.seconds
        and metrics["peak_sample_bytes"] <= metrics["baseline_bytes"] + 32 * 1024 * 1024,
        "invalid endurance result",
    )
    mixed(run, cli, examples, home, args, receipt)
    receipt["stage"] = "offline history"
    for binary in (prefix / "bin").glob("biosphere-*"):
        binary.unlink()
    exported = json.loads(run(cli, "sdk", "inspect", history))["export_sha256"]
    require(
        exported == digest(history / "history.json") == HISTORY,
        "historical output changed",
    )
    receipt["history_sha256"] = exported
    receipt["stage"] = "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("backend", choices=["cpu", "metal", "cuda", "rocm"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument(
        "--mixed-seconds", type=int, default=0, help="minimum duration, always run one full cycle"
    )
    args = parser.parse_args()
    if not 0 <= args.mixed_seconds <= 259200:
        parser.error("expected 0 to 259200 mixed seconds")
    if not 1 <= args.seconds <= 86400:
        parser.error("expected 1 to 86400 seconds")
    result = {
        "protocol": "E13-v2",
        "backend": args.backend,
        "requested_seconds": args.seconds,
        "system": platform.system(),
        "machine": platform.machine(),
        "status": "failed",
        "release_qualified": False,
    }
    args.output = args.output.absolute()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.journal = args.output.with_suffix(".jsonl")
    receipt = args.output.with_suffix(".json")
    markdown = args.output.with_suffix(".md")
    # Reserve a fresh stem before launching a worker. A hard interruption leaves
    # an explicit unfinished record and the samples published up to that point.
    if any(path.exists() or path.is_symlink() for path in (args.journal, receipt, markdown)):
        parser.error("choose a fresh E13 output stem")
    args.journal.touch(exist_ok=False)
    with receipt.open("x") as stream:
        json.dump({**result, "status": "unfinished"}, stream)
    markdown.touch(exist_ok=False)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            exercise(args, Path(tmp).resolve(), result)
        result["journal_sha256"] = digest(args.journal)
        result["status"] = "passed"
        verify(result, args.journal)
    except BaseException as exc:
        result["status"] = "failed"
        result["journal_sha256"] = digest(args.journal)
        result["failure"] = str(exc)
        raise
    finally:
        with tempfile.NamedTemporaryFile(mode="w", dir=receipt.parent, delete=False) as pending:
            pending.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        Path(pending.name).replace(receipt)
        summary = f"# E13 v2 on {args.backend}\n\nThe {args.seconds}-second endurance and recovery check {result['status']}. Release qualification remains open.\n"
        if result["status"] == "passed":
            m = result["endurance"]
            summary += f"""
The relocated package recovered 20 frames from tick 12. After two file-size
limit errors, the rebuilt catalog retained all four attempts including the
crash. Both reports matched byte for byte. Offline history matched BS-009.

{m["device"]} completed {m["measured_steps"]:,} measured updates in {m["seconds"]:.3f} seconds.
Maximum sampled RSS growth was {m["peak_sample_bytes"] - m["baseline_bytes"]:,} bytes
across {m["rss_samples"]} samples.

The mixed workload completed {result["mixed"]["campaigns"]} campaigns in {result["mixed"]["seconds"]:.3f}
seconds. All Life, Gray–Scott and hypergraph reports reconciled.
"""
        markdown.write_text(summary)


if __name__ == "__main__":
    main()
