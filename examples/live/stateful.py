#!/usr/bin/env python3
"""Stateful integer walk. Level 3 checkpoints, Level 4 views and Level 5 patches."""

import hashlib
import json
import random
import socket
import sys
import time
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("invalid external control")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def send(channel, message):
    data = json.dumps(message, separators=(",", ":")).encode()
    require(len(data) <= 4096)
    channel.sendall(len(data).to_bytes(4, "big") + data)


def receive(stream):
    size = int.from_bytes(stream.read(4), "big")
    require(0 < size <= 4096)
    return json.loads(stream.read(size))


def edit(channel, stream, hello, state, fault):
    # The host can ask about an uncertain request. The same ID must have
    # the same effect even if the original acknowledgement was lost.
    requests = 0
    while True:
        frame = receive(stream)
        if frame == {**hello, "kind": "advance"}:
            return
        require(hello["level"] >= 5 and frame["kind"] in ("patch", "status"))
        patch = frame["patch"]
        key = frame["request_id"]
        require(isinstance(key, str) and len(key) == 64)
        require(
            frame
            == {
                **hello,
                "kind": frame["kind"],
                "request_id": key,
                "patch": patch,
                "tick": state["tick"],
            }
        )
        known = state["commands"].get(key)
        require(known is None or known == patch)
        if frame["kind"] == "status":
            if fault == "silence":
                continue
            applied = known is not None and fault != "stale_status"
            send(channel, {**frame, "kind": "applied" if applied else "unknown"})
            continue
        requests += 1
        if fault == "drop_request" and requests == 1:
            continue
        if known is None:
            require(set(patch) == {"field", "expected", "delta"} and patch["field"] == "position")
            require(patch["expected"] == state["position"] and type(patch["delta"]) is int)
            position = state["position"] + patch["delta"]
            require(-(2**63) <= position < 2**63)
            state["position"] = position
            state["commands"][key] = patch
        if requests == 1 and fault in ("drop_ack", "stale_status", "silence"):
            continue
        send(channel, {**frame, "kind": "applied"})


def run(job, folder, channel, stream):
    level = job["adapter_level"]
    params = job["parameters"]
    total = params["steps"]
    require(3 <= level <= 5 and type(total) is int and 1 <= total <= 255)
    rng = random.Random(job["seed"])
    state = {"tick": 0, "position": 0, "commands": {}, "total": total, "seed": job["seed"]}
    source = None
    if "restore" in job:
        raw = (folder.parents[2] / "restore.bin").read_bytes()
        source = digest(raw)
        require(source == job["restore"]["sha256"])
        state = json.loads(raw)
        require(
            state["tick"] == job["restore"]["tick"]
            and state["total"] == total
            and state["seed"] == job["seed"]
        )
        version, values, spare = state["random"]
        rng.setstate((version, tuple(values), spare))
    hello = receive(stream)
    expected = {k: job[k] for k in ("protocol", "run_id", "attempt_id")}
    expected.update(
        level=level,
        kind="hello",
        seq=0,
        request_id=job["attempt_id"],
        payload_ref=None,
        restore_sha256=source,
        capabilities={
            "progress": True,
            "pause": True,
            "restore": True,
            "inspect": level >= 4,
            "patch": level >= 5,
        },
    )
    require(hello == expected)
    send(channel, {**hello, "kind": "ready"})
    edit(channel, stream, hello, state, params.get("fault"))
    seq = 0
    while True:
        seq += 1
        state["random"] = rng.getstate()
        data = json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
        (folder / "state.bin").write_bytes(data)
        point = {
            **hello,
            "kind": "progress",
            "seq": seq,
            "tick": state["tick"],
            "total": total,
            "value": state["position"],
            "sha256": digest(data),
            "payload_ref": "state.bin",
        }
        if level >= 4:
            point["view"] = {"type": "int64", "fields": {"position": state["position"]}}
        send(channel, point)
        response = receive(stream)
        require(response == {**hello, "seq": seq, "kind": response["kind"]})
        if response["kind"] == "pause":
            send(channel, {**response, "kind": "paused"})
            return
        require(response["kind"] == "advance")
        if state["tick"] == total:
            break
        time.sleep(params.get("delay_ms", 0) / 1000)
        state["position"] += rng.choice((-1, 1))
        state["tick"] += 1
    result = {k: job[k] for k in ("protocol", "run_id", "attempt_id")}
    (folder / "result.json").write_text(json.dumps({**result, "value": state["position"]}) + "\n")


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[3])) as channel, channel.makefile("rb") as stream:
        run(json.loads(Path(sys.argv[1]).read_bytes()), Path(sys.argv[2]), channel, stream)
