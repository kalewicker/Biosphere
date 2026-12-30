"""Single-slot pull worker. The destination selects local stdio or an enrolled SSH host alias."""

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

from .protocol import (
    PLAN,
    ROOT,
    assignment,
    binary,
    describe,
    encode,
    parse,
    require,
    sha,
    validate_output,
    validate_worker,
)


def contact(destination, name, message):
    if destination.startswith("ssh:"):
        alias = destination[4:]
        require(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", alias), "expected SSH host alias")
        # The enrolled public key's forced command fixes both queue and worker name.
        cmd = [
            "ssh",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oClearAllForwardings=yes",
            alias,
        ]
    else:
        cmd = [sys.executable, "-m", "distributed", "rpc", str(Path(destination).resolve()), name]
    raw = subprocess.check_output(cmd, input=encode(message), cwd=ROOT, timeout=25)
    return parse(raw)


def collect(out, lease):
    trace = parse((out / "evidence.json").read_bytes())
    result = parse((out / "result.json").read_bytes())
    chunks = {sha(raw): raw for raw in ((out / f"{t}.life").read_bytes() for t in range(0, 49, 4))}
    output = {"trace": trace, "result": result}
    validate_output(lease, output, chunks)
    return dict(output, chunks={k: v.hex() for k, v in chunks.items()})


def compute(lease, exe, send):
    job = lease["job"]
    key = job["attempt_id"]
    require(sha(exe.read_bytes()) == job["binary_sha256"], "changed executable")
    heartbeat = {"op": "heartbeat", "attempt": key, "elapsed_ms": 0, "steps": 0}
    status = send(heartbeat)
    if status == "expired":
        return dict(heartbeat, op="finish", error="expired before launch")
    require(status == "renewed", "invalid heartbeat response")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        jobfile = root / "job.json"
        jobfile.write_bytes(encode(job))
        out = root / "output"
        out.mkdir()
        start = time.monotonic_ns()

        def elapsed():
            return (time.monotonic_ns() - start) // 1_000_000

        def progress():
            return max((t for t in range(0, 49, 4) if (out / f"{t}.life").is_file()), default=0)

        output = {}
        try:
            with subprocess.Popen(
                [exe, jobfile, out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ) as proc:
                # Keep the native work limit independent of a stalled SSH heartbeat.
                def stop():
                    if proc.poll() is None:
                        output["error"] = "timeout"
                        proc.kill()

                timer = Timer(PLAN["timeout_seconds"], stop)
                timer.start()
                try:
                    while True:
                        try:
                            code = proc.wait(timeout=0.5)
                            break
                        except subprocess.TimeoutExpired:
                            if elapsed() >= PLAN["timeout_seconds"] * 1000:
                                output["error"] = "timeout"
                                break
                            try:
                                status = send(
                                    dict(heartbeat, elapsed_ms=elapsed(), steps=progress())
                                )
                            except (OSError, subprocess.SubprocessError, ValueError):
                                # Continue within the fixed budget. The coordinator fences late work.
                                continue
                            if status == "expired":
                                output["error"] = "expired during execution"
                                break
                finally:
                    timer.cancel()
                    timer.join()
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            if not output:
                output = {"error": f"exit {code}"} if code else collect(out, lease)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            output = {"error": f"worker failure: {type(exc).__name__}"}
        return dict(output, op="finish", attempt=key, elapsed_ms=elapsed(), steps=progress())


def work(directory, backend, memory, name, spool, send, hold=False):
    desc = describe(directory, backend, memory)
    lease = send({"op": "pull", "descriptor": desc})
    if lease is None:
        return {"status": "idle"}
    validate_worker(desc, lease["profile"])
    expected = assignment(
        lease["campaign"],
        lease["profile"],
        name,
        desc,
        lease["scene"],
        lease["generation"],
        lease.get("decision"),
    )
    require(
        encode(expected) == encode(lease) and 1 <= lease["generation"] <= PLAN["max_attempts"],
        "lease identity or plan mismatch",
    )
    spool.mkdir(parents=True, exist_ok=True)
    key = lease["job"]["attempt_id"]
    path = spool / (key + ".json")
    # Claim local execution once, even if the same response is replayed.
    with (spool / (key + ".lease")).open("xb") as f:
        f.write(encode(lease))
    msg = compute(lease, binary(directory, backend), send)
    pending = path.with_suffix(".pending")
    with pending.open("xb") as f:
        f.write(encode(msg))
        f.flush()
        os.fsync(f.fileno())
    pending.rename(path)
    return {"status": "held" if hold else send(msg), "receipt": str(path)}
