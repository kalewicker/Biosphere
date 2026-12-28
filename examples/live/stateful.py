#!/usr/bin/env python3
"""Stateful integer walk. Levels 3–5 and Level 6 water-powered exchanges."""

import hashlib
import json
import random
import socket
import sys
import time
from fractions import Fraction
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


PORTS = {
    "inputs": {
        "inlet": {"type": "resource", "unit": "water", "capacity": 4},
        "enabled": {"type": "bool", "unit": "switch"},
    },
    "outputs": {
        "tank": {"type": "resource", "unit": "water", "capacity": 64},
        "hungry": {"type": "bool", "unit": "switch"},
        "cycles": {"type": "uint64", "unit": "count"},
        "position": {"type": "int64", "unit": "distance"},
    },
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def exchange(job, folder, channel, stream):
    """A water-powered walk. The host owns every committed snapshot."""
    config = job["config"]
    require(
        set(config) == {"rate", "seed"}
        and type(config["seed"]) is int
        and type(config["rate"]) is int
        and 1 <= config["rate"] <= 4
    )
    require(job["ports"] == PORTS and job["protocol"] == 1)
    base = {key: job[key] for key in ("protocol", "level", "run_id", "attempt_id", "node")}
    hello = dict(
        base, kind="hello", seq=0, request_id=digest(canonical(job)), payload_ref="job.json"
    )
    require(receive(stream) == hello)
    send(channel, dict(hello, kind="ready"))
    rng = random.Random(config["seed"])
    seq = 0
    tick = job["first"]
    expected = "restore" if job["restoring"] else "initial"
    reply = last = None
    while stream.peek(1):
        frame = receive(stream)
        kind = frame["kind"]
        if last and frame["request_id"] == last["request_id"]:
            require(frame == last or frame == dict(last, kind="status"))
            send(channel, reply)
            continue
        require(kind == expected)
        seq += 1
        tick += int(kind == "settle")
        clock = tick // job["period"]
        raw = (folder / "input.json").read_bytes()
        require(len(raw) <= 131072 and tick <= job["stop"])
        check = dict(
            base,
            kind=kind,
            seq=seq,
            tick=tick,
            clock=clock,
            payload_ref="input.json",
            sha256=digest(raw),
        )
        require(frame == dict(check, request_id=digest(canonical(check))))
        body = json.loads(raw)
        if kind == "initial":
            state = {
                "position": 0,
                "random": rng.getstate(),
                "inlet": "0",
                "tank": "0",
                "running": True,
                "cycles": 0,
            }
        elif kind == "restore":
            state = body["state"]
        else:
            require(canonical(body["state"]) == canonical(state))
            if kind == "settle":
                state["inlet"] = str(Fraction(state["inlet"]) + Fraction(body["changes"]["inlet"]))
                state["running"] = body["signals"]["enabled"]
            else:
                amount = min(1, Fraction(state["inlet"]))
                state["inlet"] = str(Fraction(state["inlet"]) - amount)
                state["tank"] = str(Fraction(state["tank"]) + amount)
                if amount:
                    version, values, spare = state["random"]
                    rng.setstate((version, tuple(values), spare))
                    state["position"] += rng.choice((-1, 1))
                    state["random"] = rng.getstate()
                    state["cycles"] += 1
        demand = min(config["rate"], 4 - Fraction(state["inlet"])) if state["running"] else 0
        ports = {
            "inlet": {"stock": state["inlet"], "request": str(demand)},
            "hungry": demand > 0,
            "tank": state["tank"],
            "cycles": state["cycles"],
            "position": state["position"],
        }
        data = canonical({"state": state, "ports": ports})
        (folder / "candidate.json").write_bytes(data)
        reply = dict(frame, kind="prepared", payload_ref="candidate.json", sha256=digest(data))
        last = frame
        expected = "advance" if kind == "settle" and tick % job["period"] == 0 else "settle"
        send(channel, reply)


def run(job, folder, channel, stream):
    if job.get("level") == 6:
        return exchange(job, folder, channel, stream)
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
