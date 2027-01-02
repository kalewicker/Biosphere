"""Pinned, read-only playback of one normalized two-copy recording."""

import hashlib
import itertools
import json
import math
import os
import re
import stat

FILES = ("protocol.json", "calibration.json", "trace.json")
UNITS = {
    "time": "ms",
    "voltage": "mV",
    "balance": "pA",
    "calcium": "mM",
    "positive_calcium_integral": "mM*ms",
    "signed_charge": "fC",
    "weight": "1",
}
OBSERVERS = {"parent_mean_ms": 20, "positive_calcium_ms": 30}
SCHEMA = "biosphere.five-site.v1"


def require(ok, message):
    if not ok:
        raise ValueError(f"five-site: {message}")


def fields(value, names, label):
    require(
        type(value) is dict and value.keys() == set(names.split()), f"{label} fields"
    )


def token(value):
    require(
        type(value) is str and re.fullmatch(r"[A-Za-z0-9_.:+-]{1,128}", value),
        "identifier",
    )


def sha(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "SHA-256")


def scalar(v):
    require(type(v) in (int, float) and -1e100 < v < 1e100, "finite scalar")
    return v


def vector(values, n=5):
    require(type(values) is list and len(values) == n, "vector length")
    for v in values:
        scalar(v)


def objects(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def read(root, name, expected):
    # Only literal, single-component filenames reach openat. Never follow redirects.
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        limit = 16 * 1024 * 1024 if name == "trace.json" else 256 * 1024
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and 0 < info.st_size <= limit,
            "single regular file within size limit",
        )
        raw = f.read(limit + 1)
    require(
        len(raw) == info.st_size and hashlib.sha256(raw).hexdigest() == expected,
        f"{name} digest",
    )
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=objects)
    except RecursionError as e:
        raise ValueError("five-site: excessive nesting") from e


def protocol(p):
    fields(
        p,
        "model_revision source_sha256 gate_definitions_sha256 sites parent units observers quadrature resting_mV voltage_clamp reset levels",
        "protocol",
    )
    token(p["model_revision"])
    sha(p["source_sha256"])
    sha(p["gate_definitions_sha256"])
    require(p["units"] == UNITS, "unit map")
    require(p["observers"] == OBSERVERS, "observer windows")
    token(p["quadrature"])
    require(
        p["resting_mV"] == -76
        and p["voltage_clamp"] is False
        and p["reset"] == "each_copy_each_episode",
        "preparation",
    )
    levels = p["levels"]
    vector(levels, 17)
    require(
        levels[0] == 0.72
        and levels[-1] == 0.88
        and all(a < b for a, b in itertools.pairwise(levels)),
        "level grid",
    )
    require(type(p["sites"]) is list and len(p["sites"]) == 5, "five sites")
    ids = []
    for site in p["sites"]:
        fields(site, "id balance_pA initial_state_sha256", "site")
        token(site["id"])
        ids.append(site["id"])
        scalar(site["balance_pA"])
        sha(site["initial_state_sha256"])
    require(len(set(ids)) == 5 and p["parent"] in ids, "site identity")
    return ids


def recording(t, ids, pins, kind):
    fields(
        t,
        "role protocol_sha256 calibration_sha256 site_order episode_id copies action reward",
        "trace",
    )
    require(t["role"] == kind, "trace partition")
    require(t["protocol_sha256"] == pins["protocol.json"], "protocol binding")
    require(t["calibration_sha256"] == pins["calibration.json"], "calibration binding")
    require(t["site_order"] == ids, "site order")
    token(t["episode_id"])
    require(type(t["action"]) is int and t["action"] in (0, 1), "chosen action")
    scalar(t["reward"])
    copies = t["copies"]
    require(type(copies) is list and len(copies) == 2, "two copies")
    for c in copies:
        fields(
            c,
            "id level_index schedule samples parent_mean_mV positive_calcium_mM_ms signed_HVA_fC signed_LVA_fC spike_count action_probability eligibility weight",
            "copy",
        )
        token(c["id"])
        require(type(c["level_index"]) is int and 0 <= c["level_index"] < 17, "level")
        require(type(c["spike_count"]) is int and c["spike_count"] >= 0, "spike count")
        require(0 <= scalar(c["action_probability"]) <= 1, "probability")
        scalar(c["parent_mean_mV"])
        for key in (
            "positive_calcium_mM_ms",
            "signed_HVA_fC",
            "signed_LVA_fC",
            "eligibility",
            "weight",
        ):
            vector(c[key])
        require(min(c["positive_calcium_mM_ms"]) >= 0, "calcium integral")
        samples = c["samples"]
        require(type(samples) is list and 2 <= len(samples) <= 50000, "sample count")
        last = -1
        for row in samples:
            fields(row, "time_ms voltage_mV calcium_mM", "sample")
            now = scalar(row["time_ms"])
            require(now > last, "sample order")
            last = now
            vector(row["voltage_mV"])
            vector(row["calcium_mM"])
            require(min(row["calcium_mM"]) >= 0, "calcium")
        require(
            samples[0]["time_ms"] == 0
            and samples[0]["voltage_mV"] == [-76] * 5
            and last >= 30,
            "initial state and observation coverage",
        )
        require(type(c["schedule"]) is list and len(c["schedule"]) <= 4096, "schedule")
        previous = 0
        for e in c["schedule"]:
            fields(e, "site time_ms level_index", "input")
            require(
                e["site"] in ids and previous <= scalar(e["time_ms"]) <= last,
                "input site and time",
            )
            previous = e["time_ms"]
            require(
                type(e["level_index"]) is int and 0 <= e["level_index"] < 17,
                "input level",
            )
    a, b = copies
    require(a["id"] != b["id"], "copy identity")
    require(
        math.isclose(
            a["action_probability"] + b["action_probability"],
            1,
            rel_tol=0,
            abs_tol=1e-9,
        ),
        "probability sum",
    )
    require(
        [x["time_ms"] for x in a["samples"]] == [x["time_ms"] for x in b["samples"]],
        "copy clocks",
    )


def playback(
    directory, manifest_sha256, calibration_sha256, synthetic=False, sample=None
):
    sha(manifest_sha256)
    sha(calibration_sha256)
    kind = "synthetic" if synthetic else "historical_regression"
    require(
        hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd,
        "requires no-follow directory access",
    )
    root = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        manifest = read(root, "manifest.json", manifest_sha256)
        fields(
            manifest,
            "schema study role access allow_full_cell_holdout permit_new_integration files",
            "manifest",
        )
        require(
            manifest["schema"] == SCHEMA
            and manifest["study"] == ("fixture" if synthetic else "v4_041_reference")
            and manifest["role"] == kind,
            "study partition",
        )
        require(
            manifest["access"] == "read_only"
            and manifest["allow_full_cell_holdout"] is False
            and manifest["permit_new_integration"] is False,
            "sealed holdout and read-only access required",
        )
        pins = manifest["files"]
        require(
            type(pins) is dict and pins.keys() == set(FILES), "exact inclusion list"
        )
        for value in pins.values():
            sha(value)
        require(
            pins["calibration.json"] == calibration_sha256,
            "independent calibration pin",
        )
        p = read(root, "protocol.json", pins["protocol.json"])
        ids = protocol(p)
        cal = read(root, "calibration.json", calibration_sha256)
        fields(
            cal, "role revision protocol_sha256 site_order coefficients", "calibration"
        )
        token(cal["revision"])
        require(
            cal["role"] == kind
            and cal["protocol_sha256"] == pins["protocol.json"]
            and cal["site_order"] == ids,
            "calibration provenance or site order",
        )
        require(
            type(cal["coefficients"]) is dict and cal["coefficients"],
            "calibration coefficients",
        )
        for name, value in cal["coefficients"].items():
            token(name)
            scalar(value)
        trace = read(root, "trace.json", pins["trace.json"])
        recording(trace, ids, pins, kind)
    finally:
        os.close(root)
    count = len(trace["copies"][0]["samples"])
    if sample is not None:
        require(type(sample) is int and 0 <= sample < count, "sample index")
        for c in trace["copies"]:
            c["samples"] = [c["samples"][sample]]
    return {
        "importer": SCHEMA,
        "mode": "recorded_trace_only",
        "manifest_sha256": manifest_sha256,
        "manifest": manifest,
        "protocol": p,
        "calibration": cal,
        "trace": trace,
        "site_index": {name: i for i, name in enumerate(ids)},
        "total_samples_per_copy": count,
        "sample_index": sample,
    }
