"""SUB06. Bounded agent phases with stable identities and exact resource exchange."""

import json
import math
from collections import defaultdict
from copy import deepcopy

from runtime.exchange import quantity
from runtime.plan import MIB, digest, encode, integer, name, read, require, unique

from . import genomes, inheritance
from .ledger import Request, settle, settle_units, spend

VERSION = "biosphere.agents.v1"
MAX_TICK = 2**31 - 1


def sequence(value, limit):
    require(isinstance(value, list) and len(value) <= limit, "invalid or excessive agent records")
    return value


def amount(value, units):
    return integer(value, 0, 2**63 - 1) if units else quantity(value)


def external(value, units):
    raw = value if units else str(value)
    amount(raw, units)
    return raw


def roster(agents):
    by_id = {}
    for a in sequence(agents, 256):
        require(
            isinstance(a, dict)
            and a.keys() - {"components", "genome", "learned", "transient"}
            == {"id", "population", "store"},
            "invalid agent",
        )
        key = name(a["id"])
        require(key not in by_id, "duplicate agent")
        name(a["population"])
        if "genome" in a:
            genomes.decode(a["genome"])
        for channel in ("components", "learned", "transient"):
            fields = a.get(channel, {})
            require(isinstance(fields, dict) and len(fields) <= 16, "invalid components")
            for field, value in fields.items():
                name(field)
                integer(value, -(2**31))
        by_id[key] = a
    return by_id


def validate(state):
    require(
        isinstance(state, dict)
        and state.keys()
        == {
            "agents",
            "stocks",
            "capacity",
            "resource",
            "activation",
            "tick",
            "queue",
            "retired",
            "used",
        },
        "invalid agent state",
    )
    tick = integer(state["tick"], 0, MAX_TICK)
    require(
        state["activation"] in ("synchronous", "asynchronous")
        and state["resource"] in ("integer", "rational"),
        "unknown model",
    )
    units = state["resource"] == "integer"
    cap = amount(state["capacity"], units)
    stocks = state["stocks"]
    require(isinstance(stocks, dict) and len(stocks) <= 512, "invalid stocks")
    for source, value in stocks.items():
        name(source)
        amount(value, units)
    agents = roster(state["agents"])
    require(
        list(agents) == sorted(agents)
        and all(amount(a["store"], units) <= cap for a in agents.values()),
        "invalid agent order or balance",
    )
    for field in ("retired", "used"):
        values = sequence(state[field], 8192)
        require(
            all(name(k) for k in values) and sorted(set(values)) == values,
            "invalid identity history",
        )
    retired = set(state["retired"])
    require(retired.isdisjoint(agents), "retired identity reused")
    events = set()
    queue = sequence(state["queue"], 2048)
    for m in queue:
        require(
            isinstance(m, dict)
            and m.keys() == {"from", "to", "sent", "due", "slot", "value", "id"},
            "invalid delivery",
        )
        sender = name(m["from"])
        require(
            (sender in agents or sender in retired) and name(m["to"]) in agents,
            "invalid sender or recipient",
        )
        sent = integer(m["sent"], 1, tick)
        integer(m["due"], tick + 1, min(MAX_TICK, sent + 4096))
        integer(m["value"], 0, 255)
        slot = integer(m["slot"], 0, 15)
        event = digest(["agents.send.v1", sender, sent, slot])
        require(m["id"] == event and event not in events, "invalid or duplicate message")
        events.add(event)
    require(queue == sorted(queue, key=delivery_order), "noncanonical delivery queue")
    require(len(encode(state)) <= 2 * MIB, "agent snapshot exceeds 2 MiB")


def delivery_order(m):
    return m["due"], m["id"]


def initial(spec):
    require(
        isinstance(spec, dict)
        and spec.keys() == {"agents", "stocks", "capacity", "resource", "activation"},
        "invalid initial world",
    )
    state = dict(deepcopy(spec), tick=0, queue=[], used=[], retired=[])
    by_id = roster(state["agents"])
    state["agents"] = [by_id[k] for k in sorted(by_id)]
    validate(state)
    return state


def snapshot(state):
    validate(state)
    body = {"schema": VERSION, "state": deepcopy(state)}
    return dict(body, sha256=digest(body))


def restore(checkpoint, expected=None):
    require(
        isinstance(checkpoint, dict)
        and checkpoint.keys() == {"schema", "state", "sha256"}
        and checkpoint["schema"] == VERSION
        and (expected is None or expected == checkpoint["sha256"]),
        "invalid agent checkpoint",
    )
    state = checkpoint["state"]
    require(encode(snapshot(state)) == encode(checkpoint), "changed agent checkpoint")
    return deepcopy(state)


def _commands(phase, actors, stocks, used, units, reserve):
    """Reserve identities even for proposals that fail their sensor gate."""
    commands = {}
    for a in sequence(phase["actions"], 256):
        require(
            isinstance(a, dict)
            and "agent" in a
            and a.keys()
            <= {"agent", "requests", "send", "birth", "death", "variation", "inheritance"},
            "invalid action buffer",
        )
        key = name(a["agent"])
        require(key in actors and key not in commands, "unknown agent or duplicate action buffer")
        commands[key] = a
        if "variation" in a or "inheritance" in a:
            require(
                "birth" in a and "genome" in actors[key], "variation requires a genome and birth"
            )
        if "birth" in a:
            reserve(amount(a["birth"], units))
        for req in sequence(a.get("requests", []), 64):
            require(
                isinstance(req, dict)
                and req.keys() - {"signal", "minimum_stock"} == {"id", "source", "amount"},
                "invalid claim",
            )
            rid = name(req["id"])
            require(rid not in used, "duplicate request ID")
            used.add(rid)
            require(name(req["source"]) in stocks, "unknown source")
            reserve(amount(req["amount"], units))
            if "minimum_stock" in req:
                amount(req["minimum_stock"], units)
            if "signal" in req:
                integer(req["signal"], 0, 255)
    require(len(used) <= 8192, "request history full")

    return commands


def _clear(groups, commands, inbox, stocks, balances, cap, units, pool, allocator):
    """Commit all accepted debits and credits together within each activation group."""
    transfers = []
    suppressed = []
    clear = allocator if allocator is not None else (settle_units if units else settle)
    for group in groups:
        claims = []
        for i, key in enumerate(group):
            signals = {m["value"] for m in inbox.get(key, [])}
            for r in sorted(commands.get(key, {}).get("requests", []), key=lambda r: r["id"]):
                if ("signal" in r and r["signal"] not in signals) or (
                    "minimum_stock" in r and stocks[r["source"]] < amount(r["minimum_stock"], units)
                ):
                    suppressed.append(r["id"])
                else:
                    claims.append((i, r))
        sources = sorted({r["source"] for _, r in claims})
        index = {k: i for i, k in enumerate(sources)}
        requests = [
            Request(index[r["source"]], i, port, amount(r["amount"], units))
            for port, (i, r) in enumerate(claims)
        ]
        remaining, received, rows = clear(
            [stocks[k] for k in sources], [balances[k] for k in group], cap, requests, pool
        )
        for row in rows:
            req = row.request
            source = sources[req.cell]
            transfers.append(
                {
                    "id": claims[req.port][1]["id"],
                    "agent": group[req.agent],
                    "source": source,
                    "available": external(stocks[source], units),
                    "requested": external(req.amount, units),
                    "accepted": external(row.accepted, units),
                }
            )
        stocks.update(zip(sources, remaining, strict=True))
        balances.update(zip(group, received, strict=True))

    return transfers, suppressed


def _lifecycle(state, tick, order, actors, commands, balances, stocks, pending, units):
    """Births inherit components and funded stock. Return the dying agent's remainder."""
    births = []
    conceptions = []
    trace_bytes = 0
    deaths = []
    retired = set(state["retired"])
    next_agents = []
    for key in order:
        a = actors[key]
        action = commands.get(key, {})
        for slot, m in enumerate(sequence(action.get("send", []), 16)):
            require(
                isinstance(m, dict)
                and m.keys() == {"to", "delay", "value"}
                and name(m["to"]) in actors,
                "invalid message",
            )
            due = integer(tick + integer(m["delay"], 1, 4096))
            pending.append(
                {
                    "id": digest(["agents.send.v1", key, tick, slot]),
                    "from": key,
                    "to": m["to"],
                    "sent": tick,
                    "slot": slot,
                    "due": due,
                    "value": integer(m["value"], 0, 255),
                }
            )
        if "birth" in action:
            grant = amount(action["birth"], units)
            remainder = spend(balances[key], grant)
            child = digest(["agents.birth.v1", key, tick])
            require(child not in actors and child not in retired, "birth identity collision")
            if "genome" in a:
                offspring, attempt = inheritance.conceive(actors, key, action, child, tick)
                trace_bytes += len(encode(attempt))
                require(trace_bytes <= 2 * MIB, "mutation history exceeds 2 MiB")
                conceptions.append(attempt)
            else:
                offspring = dict(deepcopy(a), id=child, store=action["birth"])
                offspring.pop("learned", None)
                offspring.pop("transient", None)
            if "genome" not in a or offspring["genome"] is not None:
                balances[key] = remainder
                next_agents.append(offspring)
                births.append({"parent": key, "child": child, "store": action["birth"]})
        if "death" in action:
            source = name(action["death"])
            require(source in stocks, "missing death return stock")
            stocks[source] += balances[key]
            deaths.append(
                {"agent": key, "source": source, "returned": external(balances[key], units)}
            )
            retired.add(key)
        else:
            next_agents.append(dict(a, store=external(balances[key], units)))
    return next_agents, births, deaths, retired, conceptions


def advance(state, phase, pool=None, *, allocator=None):
    """Stage all effects privately. No caller-owned state changes on failure."""
    # Callers may keep any storage order between commits.
    if isinstance(state, dict) and "agents" in state:
        indexed = roster(state["agents"])
        state = dict(state, agents=[indexed[k] for k in sorted(indexed)])
    validate(state)
    synchronous = state["activation"] == "synchronous"
    require(
        isinstance(phase, dict)
        and phase.keys() == ({"actions"} if synchronous else {"actions", "order"}),
        "invalid activation phase",
    )
    tick = integer(state["tick"] + 1)
    units = state["resource"] == "integer"
    cap = amount(state["capacity"], units)
    actors = roster(state["agents"])
    order = sorted(actors) if synchronous else sequence(phase["order"], 256)
    require(
        all(name(key) for key in order) and sorted(order) == sorted(actors),
        "activation must visit each agent once",
    )
    stocks = {k: amount(v, units) for k, v in state["stocks"].items()}
    balances = {k: amount(a["store"], units) for k, a in actors.items()}
    # Bound exact arithmetic before combining unrelated denominators.
    denominator = 1

    def reserve(value):
        nonlocal denominator
        denominator = math.lcm(denominator, value.denominator)
        require(denominator.bit_length() <= 1024, "agent precision budget exceeded")

    for value in (*stocks.values(), *balances.values()):
        reserve(value)
    before = sum(stocks.values()) + sum(balances.values())
    pending = []
    inbox = defaultdict(list)
    for m in state["queue"]:
        if m["due"] == tick:
            inbox[m["to"]].append(m)
        else:
            pending.append(m)

    used = set(state["used"])
    commands = _commands(phase, actors, stocks, used, units, reserve)
    groups = [order] if synchronous else [[key] for key in order]
    require(
        allocator is None or (synchronous and units), "device requires synchronous integer agents"
    )
    transfers, suppressed = _clear(
        groups, commands, inbox, stocks, balances, cap, units, pool, allocator
    )
    next_agents, births, deaths, retired, conceptions = _lifecycle(
        state, tick, order, actors, commands, balances, stocks, pending, units
    )
    for value in (*stocks.values(), *(amount(a["store"], units) for a in next_agents)):
        reserve(value)
    after = sum(stocks.values()) + sum(amount(a["store"], units) for a in next_agents)
    require(before == after, "agent inventory residual")
    queue = sorted((m for m in pending if m["to"] not in retired), key=delivery_order)
    updated = dict(
        state,
        tick=tick,
        agents=sorted(next_agents, key=lambda a: a["id"]),
        stocks={k: external(v, units) for k, v in stocks.items()},
        queue=queue,
        used=sorted(used),
        retired=sorted(retired),
    )
    validate(updated)
    receipt = {
        "tick": tick,
        "activation": state["activation"],
        "order": order,
        "inbox": dict(inbox),
        "transfers": transfers,
        "suppressed": suppressed,
        "births": births,
        "deaths": deaths,
        "sent": [m for m in pending if m["sent"] == tick],
        "cancelled": sorted(m["id"] for m in pending if m["to"] in retired),
        "inventory": str(after),
        "residual": "0",
        "before": digest(state),
        "after": digest(updated),
    }
    if conceptions:
        rejected = defaultdict(int)
        for attempt in conceptions:
            if "rejected" in attempt["variation"]:
                rejected[attempt["variation"]["rejected"]] += 1
        receipt.update(
            conceptions=conceptions,
            rejections=dict(rejected),
            environment={"before": state["stocks"], "after": updated["stocks"]},
        )
    return deepcopy(updated), deepcopy(receipt)


def run(source, previous, *, allocator=None):
    doc = json.loads(read(source), object_pairs_hook=unique)
    require(
        isinstance(doc, dict)
        and doc.keys() == ({"phase", "initial"} if previous is None else {"phase"}),
        "expected an agent phase",
    )
    state = (
        initial(doc["initial"])
        if previous is None
        else restore(json.loads(read(previous), object_pairs_hook=unique)["checkpoint"])
    )
    updated, receipt = advance(state, doc["phase"], allocator=allocator)
    result = {"checkpoint": snapshot(updated), "receipt": receipt}
    if allocator is not None:
        result["placement"] = allocator.placement
    require(len(json.dumps(result, indent=2)) + 1 <= 4 * MIB, "agent result exceeds 4 MiB")
    return result


def replay_inheritance(state, phase, receipt):
    """Reconcile offspring and independently post the stock ledger from a trusted boundary."""
    updated, expected = advance(state, phase)
    require(
        "conceptions" in expected and encode(receipt) == encode(expected),
        "inheritance receipt mismatch",
    )
    actors = roster(state["agents"])
    survivors = roster(updated["agents"])
    actions = {a["agent"]: a for a in phase["actions"]}
    for attempt in receipt["conceptions"]:
        action = actions[attempt["parent"]]
        child = inheritance.reconstruct(actors, action, updated["tick"], attempt)
        require(child == survivors.get(attempt["variation"]["child"]), "offspring mismatch")

    units = state["resource"] == "integer"
    stocks = {k: amount(v, units) for k, v in state["stocks"].items()}
    for transfer in receipt["transfers"]:
        stocks[transfer["source"]] -= amount(transfer["accepted"], units)
    for death in receipt["deaths"]:
        stocks[death["source"]] += amount(death["returned"], units)
    require(
        {k: external(v, units) for k, v in stocks.items()} == updated["stocks"],
        "carryover mismatch",
    )
    return updated


def common_environment(state, child, reference):
    """Create two new one-founder worlds with identical agents and distinct stock histories."""
    validate(state)
    require(
        isinstance(reference, dict) and reference.keys() == state["stocks"].keys(),
        "incompatible stock reset",
    )
    specimen = roster(state["agents"]).get(name(child))
    require(specimen is not None, "missing specimen")
    spec = {k: state[k] for k in ("activation", "resource", "capacity")}
    return {
        key: initial(dict(spec, agents=[specimen], stocks=stocks))
        for key, stocks in (("resident", state["stocks"]), ("common", reference))
    }
