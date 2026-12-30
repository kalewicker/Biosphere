"""Bounded protocol for the two L1 boundary treatments, with exact CPU oracle."""

import json
import platform
import re
import struct
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "examples/distributed-e11.json").read_bytes())
ORACLE = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())
PROFILES = {
    "cpu": ["cpu"],
    "apple": ["metal", "cpu"],
    "mixed": ["metal", "cuda", "rocm"],
    "cuda": ["cuda"],
    "rocm": ["rocm"],
}
SYSTEM = {"metal": "Darwin", "cuda": "Linux", "rocm": "Linux"}
LIMIT = 65536


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def sha(raw):
    return sha256(raw).hexdigest()


def digest(obj):
    return sha(encode(obj))


def parse(raw):
    require(len(raw) <= LIMIT, "oversize message")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate field")
        return dict(pairs)

    return json.loads(raw, object_pairs_hook=unique)


def reflect(cells, axis):
    return [[10 - x if axis == "x" else x, 8 - y if axis == "y" else y] for x, y in cells]


def frames(scene, axis=None):
    result = {}
    for t in range(0, 49, 4):
        cells = bytearray(99)
        for x, y in reflect(ORACLE[scene][t], axis):
            cells[y * 11 + x] = 1
        raw = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, scene == "torus", t) + cells
        result[str(t)] = raw
    return result


EXPECTED = {name: frames(name) for name in PLAN["models"]}
PROFILE = digest([PLAN, {k: ORACLE[k] for k in EXPECTED}])


def binary(directory, backend):
    require(backend in ("cpu", *SYSTEM), "unknown backend")
    return directory / ("biosphere-life" + ("" if backend == "cpu" else "-" + backend))


def describe(directory, backend, memory):
    exe = binary(directory, backend)
    return {
        "backend": backend,
        "system": platform.system(),
        "arch": platform.machine(),
        "slots": 1,
        "memory_mib": memory,
        "profile": PROFILE,
        "binary": sha(exe.read_bytes()),
    }


def validate_worker(desc, profile):
    require(
        set(desc) == {"backend", "system", "arch", "slots", "memory_mib", "profile", "binary"},
        "invalid worker descriptor",
    )
    backend = desc["backend"]
    require(backend in PROFILES[profile] and desc["profile"] == PROFILE, "incompatible profile")
    require(backend == "cpu" or SYSTEM[backend] == desc["system"], "wrong platform")
    require(
        type(desc["slots"]) is int
        and desc["slots"] == 1
        and type(desc["memory_mib"]) is int
        and desc["memory_mib"] >= PLAN["memory_mib"],
        "insufficient capacity",
    )
    require(re.fullmatch("[a-f0-9]{64}", desc["binary"]), "invalid plugin digest")


def assignment(campaign, profile, name, desc, scene, generation, decision=None):
    backend = desc["backend"]
    dispatch = {}
    if decision is None:
        model = PLAN["models"][scene]
        run = digest([PROFILE, campaign, backend, scene])
    else:
        from .policy import proposal

        base, axis = scene.split("-")
        require(
            base in EXPECTED
            and axis in ("x", "y")
            and isinstance(decision, str)
            and re.fullmatch("[a-f0-9]{64}", decision),
            "invalid policy lease",
        )
        parent = PLAN["models"][base]
        model = dict(
            parent, initial=dict(parent["initial"], cells=reflect(parent["initial"]["cells"], axis))
        )
        dispatch = {"decision": decision, "child": proposal(backend, scene, decision)["id"]}
        run = digest([PROFILE, campaign, dispatch])
    attempt = digest([run, generation, name, desc])
    job = {
        "protocol": 1,
        "backend": backend,
        "model": model,
        "seed": PLAN["seed"],
        "record": PLAN["record"],
        "stop": PLAN["stop"],
        "binary_sha256": desc["binary"],
        "run_id": run,
        "attempt_id": attempt,
    }
    return {
        **dispatch,
        "campaign": campaign,
        "profile": profile,
        "scene": scene,
        "worker": name,
        "generation": generation,
        "job": job,
        "plan_sha256": digest(job),
        "artifact_profile": PROFILE,
    }


def validate_output(lease, output, chunks):
    job = lease["job"]
    scene = lease["scene"]
    trace = output["trace"]
    backend = job["backend"]
    base, _, axis = scene.partition("-")
    expected_frames = frames(base, axis) if axis else EXPECTED[scene]
    counts = list(map(len, ORACLE[base]))
    result = {
        "protocol": 1,
        "attempt_id": job["attempt_id"],
        "run_id": job["run_id"],
        "value": counts[-1],
    }
    require(encode(output["result"]) == encode(result), "wrong attempt or result")
    hashes = {k: sha(raw) for k, raw in expected_frames.items()}
    require(
        all(chunks.get(hashes[k]) == raw for k, raw in expected_frames.items()),
        "incomplete or incorrect frames",
    )
    expected = {
        "protocol": 1,
        "backend": backend,
        "operation": "lattice.life.step.v1",
        "start": 0,
        "dispatches": 48,
        "counts": counts,
        "frames": list(range(0, 49, 4)),
        "checkpoints": list(range(0, 49, 12)),
        "sha256": hashes,
    }
    require(
        encode({k: v for k, v in trace.items() if k != "placement"}) == encode(expected),
        "invalid evidence",
    )
    p = trace["placement"]
    require(
        p["policy"] == "require"
        and p["count_backend"] == backend
        and p["count_samples"] == 49
        and p["completed_steps"] == 48
        and p["device"]
        and p["runtime"]
        and (p["device"] == "host CPU") == (backend == "cpu")
        and p["kernel"] == ("cpu_life" if backend == "cpu" else "life_step"),
        "invalid placement",
    )
