#!/usr/bin/env python3
"""Adversarial Level 2 fixture with independent framing and a controllable safe delay."""

import json
import os
import signal
import socket
import sys
import time
from pathlib import Path


def frame(message):
    data = json.dumps(message).encode()
    return len(data).to_bytes(4, "big") + data


job = json.loads(Path(sys.argv[1]).read_bytes())
out = Path(sys.argv[2])
fault = job["parameters"]["fault"]
result = {key: job[key] for key in ("protocol", "run_id", "attempt_id")}
result["value"] = 42
with socket.socket(fileno=int(sys.argv[3])) as sock:
    with sock.makefile("rb") as src:
        length = int.from_bytes(src.read(4), "big")
        assert 0 < length <= 4096
        hello = json.loads(src.read(length))
    assert hello["kind"] == "hello" and hello["protocol"] == 1 and hello["level"] == 2
    assert hello["seq"] == 0 and hello["request_id"] == job["attempt_id"]
    assert hello["payload_ref"] is None
    assert hello["run_id"] == job["run_id"] and hello["attempt_id"] == job["attempt_id"]
    ready = {**hello, "kind": "ready"}
    first = {**hello, "kind": "progress", "tick": 1, "total": 4, "seq": 1, "value": -1}
    last = {**first, "tick": 4, "seq": 2, "value": 7}
    # Even valid-looking progress, endpoints and commands are inert in the logs.
    for target in (sys.stdout.buffer, sys.stderr.buffer):
        for message in (ready, first, last, result, {**last, "kind": "patch"}):
            target.write(frame(message))
        target.flush()
    if fault == "version":
        ready["protocol"] = 2
    if fault in ("limit", "overflow"):
        total = 256 if fault == "limit" else 257
        sock.sendall(frame(ready))
        for seq in range(1, total + 1):
            sock.sendall(frame({**first, "seq": seq, "tick": seq, "total": total}))
    elif fault != "logs":
        data = frame(ready) + frame(first)
        sock.sendall(data[:2])
        time.sleep(0.01)
        sock.sendall(data[2:])
        if fault == "reconnect":
            while not (out / "second").exists():
                time.sleep(0.01)
            sock.sendall(
                frame({**first, "seq": 2, "tick": 3, "value": 5}) + frame({**last, "seq": 3})
            )
        if fault in ("hold", "reconnect"):
            while not (out / "release").exists():
                time.sleep(0.01)
        if fault == "timeout":
            time.sleep(5)
        if fault == "retry" and job["ordinal"] == 1:
            # A crash after an acknowledged write must preserve that receipt.
            # sendall alone permits TCP to discard buffered bytes on abrupt exit.
            while not (out.parent / "progress.json").exists():
                time.sleep(0.01)
            if os.name == "nt":
                import ctypes

                ctypes.windll.kernel32.ExitProcess(0xC0000005)
            os.kill(os.getpid(), signal.SIGKILL)
        changes = {
            "stale": {"attempt_id": "wrong"},
            "request": {"request_id": "unknown"},
            "run": {"run_id": "unknown"},
            "command": {"kind": "patch"},
            "gap": {"seq": 3},
            "backwards": {"tick": 0},
            "total": {"total": 5},
            "conflict": {"seq": 1},
            "fractional": {"value": 0.25},
            "boolean": {"seq": True},
            "reference": {"payload_ref": "other.json"},
        }
        if fault == "flood":
            sock.sendall(frame(last) * 1023)
        elif fault == "oversized":
            sock.sendall((4097).to_bytes(4, "big"))
        elif fault == "truncated":
            sock.sendall(frame(last)[:-1])
        elif fault not in ("incomplete", "reconnect"):
            sock.sendall(frame(first) + frame({**last, **changes.get(fault, {})}) + frame(first))
(out / "result.json").write_text(json.dumps(result))
