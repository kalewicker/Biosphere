"""SUB15. Clocked child reservoirs and delayed transfers inside one joint commit."""

from copy import deepcopy
from fractions import Fraction

from .exchange import quantity
from .plan import digest, encode, integer, name, require

STATE_BYTES = 32768


def initial():
    return {"active": {}, "lineage": {}, "pending": {}, "closed": {}}


def validate(spec, ports, stop):
    require(
        isinstance(spec, dict)
        and spec.keys() == {"port", "policy", "worlds", "messages"}
        and spec["policy"] == "cancel",
        "Expected subworld cancellation policy",
    )
    port = ports.get(spec["port"], {})
    require(port.get("type") == "resource" and port["output"], "Expected enclosing resource output")
    worlds = spec["worlds"]
    require(isinstance(worlds, dict) and 1 <= len(worlds) <= 16, "Expected 1–16 child reservoirs")
    for alias, w in worlds.items():
        name(alias)
        require(
            isinstance(w, dict)
            and w.keys() == {"birth", "retire", "parents", "amount", "period", "release"},
            "Invalid child reservoir",
        )
        birth = integer(w["birth"], 1, stop)
        if w["retire"] is not None:
            integer(w["retire"], birth + 1, stop)
        integer(w["period"], 1, stop)
        require(quantity(w["amount"]) > 0 and quantity(w["release"]) >= 0, "Invalid child stock")
        p = w["parents"]
        require(
            isinstance(p, list) and len(p) <= 4 and len(set(p)) == len(p), "Invalid child parents"
        )

    def alive(alias, t):
        return (
            alias in worlds
            and worlds[alias]["birth"] < t
            and (worlds[alias]["retire"] or stop + 1) > t
        )

    for w in worlds.values():
        require(all(alive(p, w["birth"]) for p in w["parents"]), "Missing live ancestor")
    messages = spec["messages"]
    require(isinstance(messages, dict) and len(messages) <= 32, "Subworld message limit")
    for key, m in messages.items():
        name(key)
        require(
            isinstance(m, dict) and m.keys() == {"tick", "delay", "from", "to", "amount"},
            "Invalid subworld message",
        )
        tick = integer(m["tick"], 1, stop)
        integer(m["delay"], 1, stop - tick)
        require(
            m["from"] != m["to"]
            and all(alive(m[k], tick) for k in ("from", "to"))
            and quantity(m["amount"]) > 0,
            "Invalid message endpoints or amount",
        )
    replay(spec, stop)


def held(state):
    return sum((quantity(w["stock"]) for w in state["active"].values()), Fraction()) + sum(
        (quantity(m["amount"]) for m in state["pending"].values()), Fraction()
    )


def advance(spec, previous, tick):
    """Prepare a complete child transition. No host or child spends incoming credits."""
    state = deepcopy(previous)
    active = state["active"]
    lineage = state["lineage"]
    pending = state["pending"]
    events = []
    debit = credit = Fraction()
    retiring = {k for k, w in spec["worlds"].items() if w["retire"] == tick}
    incoming = {k: Fraction() for k in active}
    for mid, msg in sorted(pending.items()):
        cancel = bool(retiring.intersection((msg["from"], msg["to"])))
        if not cancel and msg["due"] > tick:
            continue
        action = "cancel" if cancel else "deliver"
        recipient = msg["from"] if cancel else msg["to"]
        incoming[recipient] += quantity(msg["amount"])
        require(mid not in state["closed"], "Duplicate message resolution")
        state["closed"][mid] = [tick, action]
        del pending[mid]
        events.append(
            {"id": mid, "action": action, "recipient": recipient, "amount": msg["amount"]}
        )
    for key, m in sorted(spec["messages"].items()):
        if m["tick"] != tick:
            continue
        sender = active[m["from"]]
        remaining = quantity(sender["stock"]) - quantity(m["amount"])
        require(remaining >= 0, "Subworld message overdraft")
        sender["stock"] = str(remaining)
        mid = digest(["send.v1", key, m, lineage[m["from"]]["id"], lineage[m["to"]]["id"]])
        require(mid not in pending and mid not in state["closed"], "Duplicate message")
        pending[mid] = {**m, "due": tick + m["delay"]}
        events.append({"id": mid, "action": "send", **pending[mid]})
    for alias in sorted(active):
        w = spec["worlds"][alias]
        child = active[alias]
        stock = quantity(child["stock"])
        if alias in retiring:
            amount = stock + incoming[alias]
            credit += amount
            lineage[alias]["retired"] = tick
            events.append(
                {
                    "action": "retire",
                    "id": lineage[alias]["id"],
                    "amount": str(amount),
                    "clock": child["clock"],
                }
            )
            del active[alias]
            continue
        if (tick - w["birth"]) % w["period"] == 0:
            child["clock"] += 1
            amount = min(stock, quantity(w["release"]))
            stock -= amount
            credit += amount
            events.append(
                {
                    "action": "advance",
                    "id": lineage[alias]["id"],
                    "amount": str(amount),
                    "clock": child["clock"],
                }
            )
        child["stock"] = str(stock + incoming[alias])
    for alias, w in sorted(spec["worlds"].items()):
        if w["birth"] != tick:
            continue
        parents = [lineage[p]["id"] for p in w["parents"]]
        identity = digest(
            [
                "reservoir.v1",
                spec["port"],
                alias,
                tick,
                parents,
                w["amount"],
                w["period"],
                w["release"],
            ]
        )
        require(alias not in lineage, "Duplicate child identity")
        lineage[alias] = {"id": identity, "parents": parents, "born": tick, "retired": None}
        active[alias] = {"stock": w["amount"], "clock": 0}
        debit += quantity(w["amount"])
        events.append(
            {
                "action": "create",
                "id": identity,
                "alias": alias,
                "parents": parents,
                "amount": w["amount"],
            }
        )
    before, after = held(previous), held(state)
    require(before + debit - credit == after, "Subworld inventory residual")
    require(len(encode(state)) <= STATE_BYTES, "Subworld state limit")
    for value in (debit, credit, before, after):
        quantity(str(value))
    return state, {
        "events": events,
        "start": str(before),
        "end": str(after),
        "debit": str(debit),
        "credit": str(credit),
        "residual": "0",
        "state_sha256": digest(state),
    }


def replay(spec, tick):
    state = initial()
    for t in range(1, tick + 1):
        state, _ = advance(spec, state, t)
    return state


def settle(plugin, previous, tick, prior, changes, expected, transfers, postings):
    spec = plugin["subworlds"]
    port = spec["port"]
    state, row = advance(spec, previous, tick)
    spent = sum(quantity(t["accepted"]) for t in transfers if t["source"] == port)
    spent += sum(quantity(p["debit"]) for p in postings if p["from"] == port)
    require(spent + quantity(row["debit"]) <= quantity(prior[port]), "Subworld funding overdraft")
    change = quantity(row["credit"]) - quantity(row["debit"])
    changes[port] += change
    expected[port] += change
    require(
        0 <= expected[port] <= plugin["ports"][port]["capacity"], "Subworld return exceeds capacity"
    )
    row.update(port=port, unit=plugin["ports"][port]["unit"])
    return state, row


def include(plugin, inventory, state):
    unit = plugin["ports"][plugin["subworlds"]["port"]]["unit"]
    inventory[unit] = str(quantity(inventory[unit]) + held(state))


def reconcile(start, end, exchanges):
    """Audit the published suffix as a ledger, including messages already in flight."""
    pending = dict(start["pending"])
    closed = dict(start["closed"])
    stock = held(start)
    totals = {"send": 0, "deliver": 0, "cancel": 0}
    for event in exchanges:
        tick = event["tick"]
        row = event["subworlds"]
        require(stock == quantity(row["start"]), "Disconnected child inventory")
        debit = credit = Fraction()
        for item in row["events"]:
            key, op = item["id"], item["action"]
            amount = quantity(item["amount"])
            if op == "create":
                debit += amount
            elif op in ("advance", "retire"):
                credit += amount
            elif op == "send":
                require(key not in pending and key not in closed, "Duplicate dispatch")
                pending[key] = {k: v for k, v in item.items() if k not in ("action", "id")}
            else:
                require(
                    op in ("deliver", "cancel") and key in pending, "Unknown or repeated resolution"
                )
                msg = pending.pop(key)
                target = msg["to"] if op == "deliver" else msg["from"]
                require(
                    item["recipient"] == target
                    and item["amount"] == msg["amount"]
                    and (tick == msg["due"] if op == "deliver" else tick <= msg["due"]),
                    "Misrouted child message",
                )
                closed[key] = [tick, op]
            if op in totals:
                totals[op] += 1
        stock += debit - credit
        require(
            debit == quantity(row["debit"])
            and credit == quantity(row["credit"])
            and stock == quantity(row["end"])
            and row["residual"] == "0",
            "Invalid child inventory posting",
        )
    require(
        stock == held(end) and pending == end["pending"] and closed == end["closed"],
        "Unreconciled child ledger",
    )
    return {
        **totals,
        "pending_start": len(start["pending"]),
        "pending_end": len(pending),
        "residual": "0",
    }
