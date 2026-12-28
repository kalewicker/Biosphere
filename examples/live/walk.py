#!/usr/bin/env python3
"""Level 2 adapter example. Stream one integer position per random walk tick."""

import json
import random
import socket
import struct
import sys
import time
from pathlib import Path


def frame(msg):
    data = json.dumps(msg, separators=(",", ":")).encode()
    return struct.pack("!I", len(data)) + data


def handshake(stream, job):
    size = struct.unpack("!I", stream.read(4))[0]
    if not 0 < size <= 4096:
        raise ValueError("bad handshake size")
    hello = json.loads(stream.read(size))
    expected = {
        "protocol": 1,
        "level": 2,
        "kind": "hello",
        "seq": 0,
        "run_id": job["run_id"],
        "attempt_id": job["attempt_id"],
        "request_id": job["attempt_id"],
        "payload_ref": None,
    }
    if hello != expected:
        raise ValueError("unexpected host handshake")
    return hello


def main():
    job = json.loads(Path(sys.argv[1]).read_bytes())
    rng = random.Random(job["seed"])
    steps = job["parameters"]["steps"]
    if type(steps) is not int or not 1 <= steps <= 256:
        raise ValueError("expected 1 to 256 steps")
    position = 0
    with socket.socket(fileno=int(sys.argv[3])) as channel:
        with channel.makefile("rb") as stream:
            hello = handshake(stream, job)
        channel.sendall(frame({**hello, "kind": "ready"}))
        for tick in range(1, steps + 1):
            position += rng.choice((-1, 1))
            point = {
                **hello,
                "kind": "progress",
                "seq": tick,
                "tick": tick,
                "total": steps,
                "value": position,
            }
            channel.sendall(frame(point))
            time.sleep(0.1)
    result = {key: job[key] for key in ("protocol", "run_id", "attempt_id")}
    result["value"] = position
    (Path(sys.argv[2]) / "result.json").write_text(json.dumps(result) + "\n")


if __name__ == "__main__":
    main()
