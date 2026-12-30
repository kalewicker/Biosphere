"""Append-only simulated mixed-law versions. No provider or scheduler edits."""

from copy import deepcopy

from .plan import digest, encode, integer, name, require

STATE_BYTES = 65536
CAPS = {
    "versions": 16,
    "proposals": 16,
    "evaluations": 1024,
    "per_law": 64,
    "offspring": 16,
    "complexity": 12,
    "program_bytes": 16384,
}


def authority(law, rights):
    require(law["input"] in rights["read"], "receiver read denied")
    require(set(law["targets"]) <= set(rights["write"]), "receiver write denied")
    require(law.get("op", "add") in rights["effects"], "receiver effect denied")


def cost(law):
    return 3 + len(law["targets"]) + int(law["kind"] != "euler")


def validate(spec, ports, stop):
    cfg = spec["inheritance"]
    require(
        isinstance(cfg, dict) and cfg.keys() == {"owners", "authority", "limits", "proposals"},
        "invalid inheritance descriptor",
    )
    limits = cfg["limits"]
    require(isinstance(limits, dict) and limits.keys() == CAPS.keys(), "invalid inheritance limits")
    for k, n in CAPS.items():
        integer(limits[k], 1, n)
    rights = cfg["authority"]
    nodes = {k.split("/")[0] for k in ports}
    require(isinstance(rights, dict) and rights and rights.keys() <= nodes, "unknown receiver")
    for permissions in rights.values():
        require(
            isinstance(permissions, dict) and permissions.keys() == {"read", "write", "effects"},
            "invalid receiver authority",
        )
        for field, allowed in (
            ("read", spec["initial"].keys() | spec["sensors"].keys()),
            ("write", spec["initial"].keys()),
            ("effects", {"set", "add"}),
        ):
            values = permissions[field]
            require(
                isinstance(values, list)
                and len(values) == len(set(values))
                and set(values) <= allowed,
                "invalid receiver permission",
            )
    owners = cfg["owners"]
    require(isinstance(owners, dict) and owners.keys() == spec["laws"].keys(), "missing law owner")
    for k, law in spec["laws"].items():
        require(owners[k] in rights, "unknown owner")
        authority(law, rights[owners[k]])
        require(cost(law) <= limits["complexity"], "founder complexity limit")
    require(
        len(owners) <= limits["versions"]
        and sum(len(encode(law)) for law in spec["laws"].values()) <= limits["program_bytes"],
        "founder registry limit",
    )
    commands = cfg["proposals"]
    require(
        isinstance(commands, dict)
        and 1 <= len(commands) <= 16
        and not commands.keys() & owners.keys(),
        "invalid proposal names",
    )
    for key, c in commands.items():
        name(key)
        require(
            isinstance(c, dict)
            and c.keys()
            == {"tick", "creator", "parent", "receiver", "targets", "field", "value", "lifetime"},
            "invalid proposal envelope",
        )
        integer(c["tick"], 1, stop)
        for field in ("creator", "parent", "receiver", "field"):
            name(c[field])
        require(len(encode(c)) <= 1024, "oversized proposal")


def version(key, program, owner, created, expiry, parent, creator):
    body = {
        "law": key,
        "program": program,
        "program_sha256": digest(program),
        "owner": owner,
        "created": created,
        "effective": created + 1,
        "expiry": expiry,
        "parent": parent,
        "creator": creator,
    }
    return dict(body, id=digest(["law.v1", body]))


def initial(spec):
    versions = {
        k: version(k, law, spec["inheritance"]["owners"][k], 0, None, None, None)
        for k, law in spec["laws"].items()
    }
    return {
        "versions": versions,
        "journal": [],
        "evaluations": dict.fromkeys(versions, 0),
        "emitted": 0,
        "sensors": [],
    }


def active(reg, tick):
    return {
        k: v
        for k, v in reg["versions"].items()
        if v["effective"] <= tick and (v["expiry"] is None or tick < v["expiry"])
    }


def claim(reg, limits, key):
    counts = reg["evaluations"]
    if counts[key] >= limits["per_law"] or sum(counts.values()) >= limits["evaluations"]:
        return False
    counts[key] += 1
    return True


def candidate(spec, reg, frozen, key, c, event, validator):
    cfg = spec["inheritance"]
    limits = cfg["limits"]
    require(c["parent"] in frozen, "parent inactive")
    parent = frozen[c["parent"]]
    require(parent["owner"] == frozen[c["creator"]]["owner"], "foreign parent")
    receiver = c["receiver"]
    require(receiver in cfg["authority"], "unknown receiver")
    law = deepcopy(parent["program"])
    targets = c["targets"]
    require(
        isinstance(targets, list)
        and all(isinstance(t, str) and t in law["targets"] for t in targets),
        "scope expansion",
    )
    law["targets"] = targets
    field = c["field"]
    require(field in ("bias", "gain", "value") and field in law, "forbidden mutation")
    law[field] = event["sample"] if c["value"] == "$sample" else c["value"]
    validator(law)
    require(
        law["kind"] == "euler" or field == "value" or law["gain"] == 0, "unbounded stochastic edit"
    )
    authority(law, cfg["authority"][receiver])
    lifetime = integer(c["lifetime"], 1, 64)
    require(cost(law) <= limits["complexity"], "complexity limit")
    versions = reg["versions"]
    require(
        sum(v["parent"] == parent["id"] for v in versions.values()) < limits["offspring"],
        "offspring limit",
    )
    require(len(versions) < limits["versions"], "registry limit")
    require(
        sum(len(encode(v["program"])) for v in versions.values()) + len(encode(law))
        <= limits["program_bytes"],
        "program storage limit",
    )
    return version(
        key, law, receiver, c["tick"], c["tick"] + 1 + lifetime, parent["id"], event["event"]
    )


def emit(spec, reg, frozen, tick, rows, validator):
    cfg = spec["inheritance"]
    by_key = {row["law"]: row for row in rows}
    for key, event in by_key.items():
        event["version"] = frozen[key]["id"]
        event["event"] = digest(["mixed.v1", tick, event])
    proposals = []
    for key, c in sorted(cfg["proposals"].items()):
        if c["tick"] != tick:
            continue
        source = by_key.get(c["creator"])
        record = {
            "tick": tick,
            "law": key,
            "request": c,
            "creator_row": source,
            "creator": source["event"] if source else None,
            "parent": reg["versions"].get(c["parent"], {}).get("id"),
            "accepted": False,
        }
        if not source or source["status"] != "accepted":
            record["reason"] = "creator did not commit"
        elif reg["emitted"] >= cfg["limits"]["proposals"]:
            record["reason"] = "proposal limit"
        else:
            reg["emitted"] += 1
            try:
                child = candidate(spec, reg, frozen, key, c, source, validator)
            except ValueError as exc:
                record["reason"] = str(exc)
            else:
                reg["versions"][key] = child
                reg["evaluations"][key] = 0
                record.update(
                    accepted=True,
                    version=child["id"],
                    effective=child["effective"],
                    expiry=child["expiry"],
                )
        proposals.append(record)
    reg["journal"].extend(proposals)
    require(len(encode(reg)) <= STATE_BYTES, "law registry state limit")
    return {"active": sorted(frozen), "proposals": proposals, "registry_sha256": digest(reg)}
