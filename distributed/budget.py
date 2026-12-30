"""Replayable admission and measured logical costs for the bounded Life protocol."""

from .protocol import EXPECTED, LIMIT, PLAN, PROFILES, encode, require

# A normal worker makes one pull, a launch beat, at most two beats per
# second and a finish. Allow a full request and response each time.
BOUND = {
    "worker_ms": 1000 * PLAN["timeout_seconds"],
    "steps": PLAN["stop"],
    "checkpoint_bytes": max(sum(map(len, frames.values())) for frames in EXPECTED.values()),
    "transfer_bytes": 2 * LIMIT * (3 + 2 * PLAN["timeout_seconds"]),
}


def configure(profile, policy, limits, deadline):
    count = len(PROFILES[profile]) * (len(EXPECTED) + (2 if policy else 0)) * PLAN["max_attempts"]
    require(
        isinstance(limits, dict)
        and limits.keys() <= BOUND.keys()
        and all(type(n) is int and n >= 0 for n in limits.values()),
        "invalid ledger limits",
    )
    require(deadline is None or (type(deadline) is int and deadline > 0), "invalid deadline")
    return {
        "limits": {k: limits.get(k, n * count) for k, n in BOUND.items()},
        "per_attempt": BOUND,
        "deadline_ms": deadline,
    }


def account(a, request, response, chunks):
    # Successful RPCs store frame hashes separately from content. Reconstruct
    # the canonical upload even on a duplicate that reuses stored chunks.
    if request["op"] == "finish" and "error" not in request:
        keys = set(request["trace"]["sha256"].values())
        request = dict(request, chunks={k: chunks[k].hex() for k in keys})
        a["checkpoint_bytes"] = sum(len(chunks[k]) for k in keys)
    a["transfer_bytes"] = a.get("transfer_bytes", 0) + len(encode(request)) + len(encode(response))


def ledger(config, attempts, stopped):
    rows = {}
    for key, a in attempts.items():
        spent = {
            "worker_ms": a["elapsed_ms"],
            "steps": a["steps"],
            "checkpoint_bytes": a.get("checkpoint_bytes", 0),
            "transfer_bytes": a.get("transfer_bytes", 0),
        }
        held = {
            k: 0 if a["receipt"] else max(0, n - spent[k]) for k, n in config["per_attempt"].items()
        }
        rows[key] = {"spent": spent, "held": held, "backend": a["lease"]["job"]["backend"]}

    def total(field):
        return {k: sum(row[field][k] for row in rows.values()) for k in BOUND}

    spent, held = total("spent"), total("held")
    available = {k: n - spent[k] - held[k] for k, n in config["limits"].items()}
    return {
        "attempts": rows,
        "spent": spent,
        "held": held,
        "available": available,
        "insufficient": [k for k in sorted(BOUND) if available[k] < config["per_attempt"][k]],
        "stopped": stopped,
    }
