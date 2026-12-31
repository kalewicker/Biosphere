"""Compare the frozen native family campaigns with matched CPU controls."""

import hashlib
import json
import struct

from .plan import require


def checked(path, digest):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, "native artifact digest mismatch")
    return raw


def field_error(actual, reference, cells):
    require(
        len(actual) == len(reference) == 36 + 8 * cells and actual[:36] == reference[:36],
        "field header or size changed",
    )
    maximum = 0.0
    for (x,), (y,) in zip(
        struct.iter_unpack("<f", actual[36:]), struct.iter_unpack("<f", reference[36:]), strict=True
    ):
        error = abs(x - y)
        require(error <= 2e-6 + 2e-5 * abs(y), "field tolerance exceeded")
        maximum = max(maximum, error)
    return maximum


def decisions(root, trace):
    result = []
    for row in trace["decisions"]:
        batch = row["batch"]
        data = json.loads(checked(root / f"{batch}.matches.json", row["sha256"]))
        require(data.pop("rounds") == row["rounds"], "rewrite round count mismatch")
        result.append((batch, data))
    return result


def compare(binary, tmp, engine, plan, report, device_bytes):
    placement = plan["placement"]
    backend = placement["backend"]
    digest = placement["binary_sha256"]
    checked(binary / f"biosphere-{engine}-{backend}", digest)
    cpu = json.loads((tmp / "cpu/reports/summary.json").read_bytes())
    require(
        report["placement"] == placement
        and cpu["backend"] == "cpu"
        and not cpu["failed_attempts"]
        and cpu["completed"] == report["completed"],
        "campaign placement or CPU control changed",
    )
    frames = dispatches = 0
    maximum = 0.0
    extension = {"life": "life", "field": "field", "hypergraph": "hg"}[engine]
    common = {}
    for run, ref, trace, baseline, attempt in zip(
        report["runs"], cpu["runs"], report[engine], cpu[engine], report["attempts"], strict=True
    ):
        p = trace["placement"]
        info = {k: p[k] for k in ("device", "runtime", "group_width", "kernel")}
        count = p["dispatches"] if engine == "hypergraph" else trace["dispatches"]
        require(
            attempt["selected"]
            and attempt["binary_sha256"] == digest
            and attempt["run_id"] == run["run_id"]
            and all(run[k] == ref[k] for k in ("seed", "treatment", "model_sha256"))
            and trace["backend"] == backend
            and baseline["backend"] == "cpu"
            and p["device"] == placement["device"]
            and p["policy"] == "require"
            and p["buffer_bytes"] == device_bytes
            and count > 0
            and (not common or info == common),
            "native worker evidence mismatch",
        )
        common = info
        dispatches += count
        root = tmp / "output" / run["source"] / "output"
        control = tmp / "cpu" / ref["source"] / "output"
        require(
            trace["sha256"] and trace["sha256"].keys() == baseline["sha256"].keys(),
            "native frame schedule changed",
        )
        for tick, d in trace["sha256"].items():
            name = f"{tick}.{extension}"
            actual = checked(root / name, d)
            expected = checked(control / name, baseline["sha256"][tick])
            frames += 1
            if engine == "field":
                params = plan["recipe"]["model"]["parameters"]
                maximum = max(
                    maximum, field_error(actual, expected, params["width"] * params["height"])
                )
            else:
                require(actual == expected, "native state differs from CPU")
        if engine == "life":
            require(
                p["count_backend"] == backend and trace["counts"] == baseline["counts"],
                "Life counts differ from CPU",
            )
        elif engine == "hypergraph":
            require(
                trace["decisions"] and decisions(root, trace) == decisions(control, baseline),
                "ordered rewrite decisions differ from CPU",
            )
    return {
        "placement": {
            **common,
            "backend": backend,
            "worker_sha256": digest,
            "dispatches": dispatches,
            "device_buffer_bytes": device_bytes,
        },
        "verified_frames": frames,
        **({"max_state_error": maximum} if engine == "field" else {}),
    }
