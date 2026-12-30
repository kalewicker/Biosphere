"""Bounded CPU encoders and sequential, event-addressed variation (EVO01)."""

from copy import deepcopy

from runtime.event_rng import Stream
from runtime.plan import digest, encode, integer, name, require

LIMIT = 128
SYMBOLS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
SCHEMA = {
    "direct": {"data"},
    "sequence": {"data"},
    "grammar": {"data", "rules", "steps"},
    "graph": {"data", "edges"},
    "program": {"data"},
}
SPLICES = {"insert", "delete", "duplicate", "invert", "transfer"}


def alphabet(g):
    if g["kind"] == "grammar":
        return "".join(sorted(g["rules"]))
    if g["kind"] == "program":
        return "ABDR"
    return SYMBOLS


def letters(data, allowed):
    require(
        isinstance(data, str) and 1 <= len(data) <= LIMIT and set(data) <= set(allowed),
        "invalid genome symbols",
    )


def edge(record, n):
    require(isinstance(record, list) and len(record) == 3, "expected typed edge")
    for i in record[:2]:
        integer(i, 0, n - 1)
    name(record[2])


def decode(g):
    """Validate and return detached phenotype plus work in visited/emitted symbols."""
    require(
        isinstance(g, dict) and isinstance(g.get("kind"), str) and g["kind"] in SCHEMA,
        "unknown encoding",
    )
    kind = g["kind"]
    require(g.keys() == SCHEMA[kind] | {"kind"}, "invalid genome fields")
    data = g["data"]
    if kind == "grammar":
        rules = g["rules"]
        require(
            isinstance(rules, dict)
            and 1 <= len(rules) <= 16
            and all(isinstance(k, str) and len(k) == 1 and k in SYMBOLS for k in rules),
            "invalid productions",
        )
        for rhs in rules.values():
            letters(rhs, rules)
    letters(data, alphabet(g))
    cost = len(data)
    if kind == "grammar":
        for _ in range(integer(g["steps"], 0, 16)):
            size = sum(len(rules[x]) for x in data)
            require(size <= LIMIT, "expansion limit")
            data = "".join(rules[x] for x in data)
            cost += size
    elif kind == "program":
        output = ""
        for op in data:
            if op == "D":
                require(2 * len(output) <= LIMIT, "development limit")
                output += output
            elif op == "R":
                output = output[::-1]
            else:
                require(len(output) < LIMIT, "development limit")
                output += op
            cost += len(output)
        require(output, "empty phenotype")
        data = output
    elif kind == "graph":
        edges = g["edges"]
        require(isinstance(edges, list) and len(edges) <= LIMIT, "edge limit")
        for item in edges:
            edge(item, len(data))
        require(
            edges == sorted(edges) and len(set(map(tuple, edges))) == len(edges),
            "noncanonical edges",
        )
        cost += len(edges)
        data = {"nodes": list(data), "edges": deepcopy(edges)}
    return {"phenotype": data, "cost": cost}


def validate_edit(g, edit, actors):
    require(isinstance(edit, dict) and isinstance(edit.get("op"), str), "invalid edit")
    op = edit["op"]
    fields = {"id", "op", "chance"}
    name(edit.get("id"))
    p = edit.get("chance")
    require(isinstance(p, list) and len(p) == 2, "expected probability fraction")
    integer(p[0], 0, integer(p[1]))
    if op == "edge":
        require(g["kind"] == "graph", "expected graph")
        edge(edit.get("edge"), len(g["data"]))
        fields.add("edge")
    elif op == "rule":
        require(
            g["kind"] == "grammar" and name(edit.get("symbol")) in g["rules"], "expected production"
        )
        letters(edit.get("value"), g["rules"])
        fields.update(("symbol", "value"))
    elif op in SPLICES:
        require(g["kind"] in ("sequence", "grammar", "program"), "fixed genome length")
        integer(edit.get("at"), 0, LIMIT)
        fields.add("at")
        if op == "insert":
            letters(edit.get("value"), alphabet(g))
            fields.add("value")
        else:
            integer(edit.get("length"), 1, LIMIT)
            fields.add("length")
        if op == "transfer":
            donor = actors.get(name(edit.get("donor")), {}).get("genome")
            require(donor and donor["kind"] == g["kind"], "incompatible donor")
            integer(edit.get("start"), 0, LIMIT - 1)
            fields.update(("donor", "start"))
    else:
        require(op == "substitute" and len(alphabet(g)) > 1, "invalid substitution")
    require(edit.keys() == fields, "unknown edit field")


def apply(g, edit, actors):
    """Apply one realized edit in current coordinates to a private copy."""
    op = edit["op"]
    data = g["data"]
    if op == "rule":
        g["rules"][edit["symbol"]] = edit["value"]
    elif op == "edge":
        edges = g["edges"]
        if edit["edge"] in edges:
            edges.remove(edit["edge"])
        else:
            edges.append(list(edit["edge"]))
            edges.sort()
    elif op == "substitute":
        i = edit["at"]
        require(data[i : i + 1] == edit["from"], "substitution mismatch")
        g["data"] = data[:i] + edit["value"] + data[i + 1 :]
    else:
        i = edit["at"]
        require(i <= len(data), "splice outside genome")
        end = i
        if op == "insert":
            value = edit["value"]
        elif op == "transfer":
            donor = actors[edit["donor"]]["genome"]["data"]
            j = edit["start"]
            value = donor[j : j + edit["length"]]
            require(len(value) == edit["length"], "short donor interval")
        else:
            end = i + edit["length"]
            require(end <= len(data), "short edit interval")
            segment = data[i:end]
            value = {"duplicate": segment * 2, "delete": "", "invert": segment[::-1]}[op]
        require(1 <= len(data) + len(value) - (end - i) <= LIMIT, "genome length limit")
        g["data"] = data[:i] + value + data[end:]


def validate_policy(parent, policy, actors):
    require(
        isinstance(policy, dict)
        and policy.keys() == {"seed", "edits"}
        and isinstance(policy["edits"], list)
        and len(policy["edits"]) <= 16,
        "invalid sequential variation policy",
    )
    integer(policy["seed"], 0)
    for edit in policy["edits"]:
        validate_edit(parent, edit, actors)
    require(
        len({e["id"] for e in policy["edits"]}) == len(policy["edits"]),
        "duplicate mutation identity",
    )


def vary(parent, policy, actors, child, tick):
    """One conception. Invalid policies fail the phase, nonviable edits reject the child."""
    original = decode(parent)
    validate_policy(parent, policy, actors)
    g = deepcopy(parent)
    result = original
    stream = Stream(policy["seed"], child, "mutation")
    records = []
    log = {
        "source": digest(parent),
        "child": child,
        "tick": tick,
        "policy": deepcopy(policy),
        "records": records,
    }
    for edit in policy["edits"]:
        numerator, denominator = edit["chance"]
        sites = range(len(g["data"])) if edit["op"] == "substitute" else range(1)
        record = {"id": edit["id"], "draws": [], "edits": []}
        records.append(record)
        for i in sites:
            draw = stream.bounded(tick, edit["id"], i, denominator)
            record["draws"].append(draw)
            if draw >= numerator:
                continue
            if edit["op"] == "substitute":
                old = g["data"][i]
                choices = alphabet(g).replace(old, "")
                pick = stream.bounded(tick, edit["id"], i, len(choices), slot=1)
                actual = {
                    "op": "substitute",
                    "at": i,
                    "from": old,
                    "value": choices[pick],
                    "pick": pick,
                }
            else:
                actual = {k: v for k, v in edit.items() if k not in ("chance", "id")}
                if edit["op"] == "transfer":
                    actual["source"] = digest(actors[edit["donor"]]["genome"])
            record["edits"].append(deepcopy(actual))
            try:
                apply(g, actual, actors)
            except ValueError as exc:
                log["rejected"] = str(exc)
                return None, log
        try:
            result = decode(g)
        except ValueError as exc:
            log["rejected"] = str(exc)
            return None, log
    log.update(
        result=digest(g),
        cost=result["cost"],
        phenotype=digest(result["phenotype"]),
        changed=result["phenotype"] != original["phenotype"],
    )
    return g, log


def replay(parent, policy, actors, child, tick, log):
    """Check all draws and outcomes, then reconstruct from the realized edit list."""
    expected, reference = vary(parent, policy, actors, child, tick)
    require(encode(reference) == encode(log), "mutation trace mismatch")
    if expected is None:
        return None
    g = deepcopy(parent)
    for record in log["records"]:
        for edit in record["edits"]:
            apply(g, edit, actors)
    require(encode(g) == encode(expected), "edit replay mismatch")
    return g
