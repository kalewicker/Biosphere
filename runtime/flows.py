"""Scheduled boundary fluxes. All claims use the previous committed snapshot."""

from collections import defaultdict
from fractions import Fraction

from .exchange import inspect, quantity
from .plan import integer, name, require


def validate(flows, ports, stop):
    require(isinstance(flows, dict) and len(flows) <= 16, "expected at most 16 boundary flows")
    fields = {
        "source": {"to", "amount"},
        "sink": {"from", "amount"},
        "shock": {"from", "fraction"},
        "convert": {"from", "to", "amount", "ratio"},
    }
    for key, flow in flows.items():
        name(key)
        require(isinstance(flow, dict) and flow.get("kind") in fields, "invalid boundary flow")
        kind = flow["kind"]
        require(
            set(flow) - {"gate"} == {"kind", "ticks", "budget"} | fields[kind],
            "invalid flow fields",
        )
        ticks = flow["ticks"]
        require(
            isinstance(ticks, list)
            and 1 <= len(ticks) <= stop
            and [integer(t, 1, stop) for t in ticks] == sorted(set(ticks)),
            "expected increasing flow ticks",
        )
        for field in ("from", "to"):
            if field in flow:
                require(
                    ports.get(flow[field], {}).get("type") == "resource",
                    "flow requires a resource port",
                )
        if kind == "convert":
            require(
                ports[flow["from"]]["unit"] != ports[flow["to"]]["unit"],
                "conversion requires distinct units",
            )
        if "gate" in flow:
            gate = ports.get(flow["gate"], {})
            require(
                gate.get("type") == "bool" and gate["output"], "flow gate requires a Boolean output"
            )
        for field in ("budget", "fraction", "amount", "ratio"):
            if field in flow:
                require(quantity(flow[field]) > 0, "expected positive flow quantity")
        if kind == "shock":
            require(quantity(flow["fraction"]) <= 1, "invalid shock fraction")


def settle(plugin, values, tick, spent, changes):
    """Add boundary postings to the internal ledger without spending any same-tick credits."""
    ports = plugin["ports"]
    stocks, _ = inspect(ports, values)
    remaining = {k: v + min(0, changes[k]) for k, v in stocks.items()}
    usage = dict(spent)
    rows = []
    for key, flow in sorted(plugin["flows"].items()):
        if tick not in flow["ticks"]:
            continue
        enabled = values[flow["gate"]] if "gate" in flow else True
        kind = flow["kind"]
        source, target = flow.get("from"), flow.get("to")
        amount = (
            stocks[source] * quantity(flow["fraction"])
            if kind == "shock"
            else quantity(flow["amount"])
        )
        probe = plugin.get("probes", {}).get(str(tick), {})
        if probe.get("tick") == tick and probe["edit"].get("flow") == key:
            require(enabled, "target flow gate closed")
            candidate = quantity(probe["edit"]["amount"])
            if probe["applied"]:
                amount = candidate
        used = amount if enabled else Fraction(0)
        cumulative = quantity(spent[key]) + used
        require(cumulative <= quantity(flow["budget"]), "flow budget exceeded: " + key)
        usage[key] = str(cumulative)
        quantity(usage[key])
        debit = used if source else Fraction(0)
        credit = used * quantity(flow.get("ratio", "1")) if target else Fraction(0)
        quantity(str(debit))
        quantity(str(credit))
        if source:
            remaining[source] -= debit
            require(remaining[source] >= 0, "boundary overdraft: " + source)
            changes[source] -= debit
        if target:
            changes[target] += credit
        rows.append(
            {
                "id": key,
                "kind": kind,
                "enabled": enabled,
                "from": source,
                "to": target,
                "debit": str(debit),
                "credit": str(credit),
                "spent": usage[key],
            }
        )
    expected = {k: v + changes[k] for k, v in stocks.items()}
    for k, value in expected.items():
        require(value <= ports[k]["capacity"], "boundary capacity exceeded: " + k)
        quantity(str(value))
    return expected, usage, rows


def reconcile(plugin, starting, ending, events):
    """Reconstruct suffix budgets separately for every unit from the recorded postings."""
    amounts = defaultdict(lambda: defaultdict(Fraction))
    for event in events:
        for row in event["flows"]:
            for endpoint, field in (("from", "debit"), ("to", "credit")):
                if row[endpoint]:
                    unit = plugin["ports"][row[endpoint]]["unit"]
                    amounts[unit][field] += quantity(row[field])
    result = {}
    for unit, total in starting.items():
        debit, credit = amounts[unit]["debit"], amounts[unit]["credit"]
        require(
            Fraction(total) + credit - debit == Fraction(ending[unit]),
            "inventory residual: " + unit,
        )
        result[unit] = {"credit": str(credit), "debit": str(debit), "residual": "0"}
    return result
