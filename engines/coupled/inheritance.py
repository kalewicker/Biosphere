"""EVO02. Separate descent, subsequent edits and vertical state at conception."""

from copy import deepcopy

from runtime.plan import digest, integer, name, require

from . import genomes


def _segment(parent, start, length, actors):
    g = actors[parent]["genome"]
    require(start + length <= len(g["data"]), "parent interval outside genome")
    return {"parent": parent, "start": start, "length": length, "source": digest(g)}


def founder(actors, key, policy):
    """Build the pre-mutation encoding from the committed parent snapshot."""
    first = actors[key]["genome"]
    require(
        isinstance(policy, dict) and policy.keys() - {"cross"} == {"components", "learned"},
        "invalid inheritance policy",
    )
    g = deepcopy(first)
    parents = [key]
    if "cross" in policy:
        cross = policy["cross"]
        require(
            isinstance(cross, dict) and cross.keys() == {"mate", "prefix", "start", "length"},
            "invalid crossover",
        )
        mate = name(cross["mate"])
        second = actors.get(mate, {}).get("genome")
        require(
            mate != key
            and second
            and first["kind"] in ("direct", "sequence")
            and second["kind"] == first["kind"],
            "incompatible parents",
        )
        parents.append(mate)
        prefix = integer(cross["prefix"], 1, genomes.LIMIT)
        start = integer(cross["start"], 0, genomes.LIMIT - 1)
        length = integer(cross["length"], 1, genomes.LIMIT)
        if first["kind"] == "direct":
            require(
                len(first["data"]) == len(second["data"]) == prefix + length and start == prefix,
                "unaligned direct crossover",
            )
        intervals = [_segment(key, 0, prefix, actors), _segment(mate, start, length, actors)]
        g["data"] = first["data"][:prefix] + second["data"][start : start + length]
        genomes.decode(g)
    else:
        intervals = [_segment(key, 0, len(first["data"]), actors)]

    vertical = {}
    for channel in ("components", "learned"):
        sources = policy[channel]
        require(isinstance(sources, dict) and len(sources) <= 16, "invalid vertical state")
        vertical[channel] = {}
        for field, source in sources.items():
            require(
                name(source) in parents and name(field) in actors[source].get(channel, {}),
                "invalid vertical source",
            )
            vertical[channel][field] = {"parent": source, "value": actors[source][channel][field]}
    return g, {"intervals": intervals, "vertical": vertical, "transient": "reset"}


def _origins(intervals, log, actors):
    """Propagate source coordinates through realized splices in sequential order."""
    loci = [
        ["parent", s["parent"], i]
        for s in intervals
        for i in range(s["start"], s["start"] + s["length"])
    ]
    transfers = []
    for record in log["records"]:
        for edit in record["edits"]:
            op = edit["op"]
            if op in ("edge", "rule"):
                continue
            i = edit["at"]
            if op == "substitute":
                loci[i] = ["mutation", record["id"], i]
            elif op == "insert":
                loci[i:i] = [["mutation", record["id"], j] for j in range(len(edit["value"]))]
            elif op == "transfer":
                start = edit["start"]
                donor = edit["donor"]
                transfers.append(
                    {
                        "id": record["id"],
                        "donor": donor,
                        "start": start,
                        "length": edit["length"],
                        "source": digest(actors[donor]["genome"]),
                    }
                )
                loci[i:i] = [
                    ["transfer", record["id"], j] for j in range(start, start + edit["length"])
                ]
            else:
                end = i + edit["length"]
                part = loci[i:end]
                loci[i:end] = {"delete": [], "duplicate": part * 2, "invert": part[::-1]}[op]
    return loci, transfers


def conceive(actors, key, action, child, tick):
    parent = actors[key]
    policy = action.get(
        "inheritance",
        {"components": dict.fromkeys(parent.get("components", {}), key), "learned": {}},
    )
    base, record = founder(actors, key, policy)
    variation = action.get("variation", {"seed": 0, "edits": []})
    genome, log = genomes.vary(base, variation, actors, child, tick)
    if genome is not None:
        record["loci"], record["transfers"] = _origins(record["intervals"], log, actors)
        require(len(record["loci"]) == len(genome["data"]), "invalid locus accounting")
    offspring = {
        "id": child,
        "population": parent["population"],
        "store": action["birth"],
        "genome": genome,
    }
    for channel, fields in record["vertical"].items():
        if fields or channel in parent:
            offspring[channel] = {k: v["value"] for k, v in fields.items()}
    return offspring, {
        "parent": key,
        "grant": action["birth"],
        "variation": log,
        "inheritance": record,
    }


def reconstruct(actors, action, tick, attempt):
    """Check a conception using trusted parents and policy, including final locus sources."""
    key = action["agent"]
    child = digest(["agents.birth.v1", key, tick])
    expected, record = conceive(actors, key, action, child, tick)
    require(digest(record) == digest(attempt), "inheritance trace mismatch")
    if expected["genome"] is None:
        return None
    info = attempt["inheritance"]
    sources = {entry["id"]: entry["donor"] for entry in info["transfers"]}
    mutations = {}
    for row in attempt["variation"]["records"]:
        for edit in row["edits"]:
            if edit["op"] == "insert":
                mutations.update({(row["id"], i): v for i, v in enumerate(edit["value"])})
            elif edit["op"] == "substitute":
                mutations[row["id"], edit["at"]] = edit["value"]
    data = []
    for kind, source, i in info["loci"]:
        if kind == "mutation":
            data.append(mutations[source, i])
        else:
            owner = source if kind == "parent" else sources[source]
            data.append(actors[owner]["genome"]["data"][i])
    require("".join(data) == expected["genome"]["data"], "locus reconstruction mismatch")
    return expected
