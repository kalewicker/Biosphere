"""Typed, synchronous transfers between committed engine snapshots."""

from collections import defaultdict
from fractions import Fraction

from engines.coupled.ledger import Request, settle

from .plan import integer, name, require


def validate_ports(ports):
    require(
        isinstance(ports, dict) and set(ports) == {"inputs", "outputs"}, "invalid coupler ports"
    )
    for side in ports.values():
        require(isinstance(side, dict) and len(side) <= 8, "invalid port list")
        for key, spec in side.items():
            name(key)
            require(
                isinstance(spec, dict)
                and spec.get("type") in ("int64", "uint64", "bool", "bits256", "resource"),
                "unsupported port type",
            )
            stock = spec["type"] == "resource"
            require(
                set(spec) == ({"type", "unit", "capacity"} if stock else {"type", "unit"}),
                "invalid port declaration",
            )
            name(spec["unit"])
            if stock:
                integer(spec["capacity"])
    require(not ports["inputs"].keys() & ports["outputs"].keys(), "ambiguous port name")


def quantity(value):
    # No rounding, negative inventory, float coercions or unbounded exponents.
    require(
        isinstance(value, str)
        and 1 <= len(value) <= 96
        and value.isascii()
        and all(c in "0123456789/" for c in value)
        and value.count("/") <= 1
        and all(part and int(part) > 0 for part in value.split("/")[1:]),
        "invalid quantity",
    )
    result = Fraction(value)
    require(str(result) == value, "expected canonical rational quantity")
    return result


def inspect(ports, values):
    """Return each stock and reserved demand after validating all exported values."""
    expected = {k for k, s in ports.items() if s["type"] == "resource" or s["output"]}
    require(isinstance(values, dict) and set(values) == expected, "incomplete or extra port values")
    stocks, requests = {}, {}
    for key, value in values.items():
        spec = ports[key]
        kind = spec["type"]
        if kind == "resource":
            if not spec["output"]:
                require(
                    isinstance(value, dict) and set(value) == {"stock", "request"},
                    "invalid resource request",
                )
                requests[key] = quantity(value["request"])
                value = value["stock"]
            stocks[key] = quantity(value)
            require(
                stocks[key] + requests.get(key, 0) <= spec["capacity"], "resource capacity exceeded"
            )
        elif kind == "bool":
            require(type(value) is bool, "invalid Boolean signal")
        elif kind == "bits256":
            require(
                isinstance(value, str) and len(value) == 256 and set(value) <= {"0", "1"},
                "invalid binary state",
            )
        elif kind == "uint64":
            integer(value, 0, 2**64 - 1)
        else:
            integer(value, -(2**63), 2**63 - 1)
    return stocks, requests


def totals(ports, stocks):
    result = defaultdict(Fraction)
    for key, amount in stocks.items():
        result[key.split("/")[0], ports[key]["unit"]] += amount
    return dict(result)


def inventory(ports, values):
    stocks, _ = inspect(ports, values)
    amounts = defaultdict(Fraction)
    for key, stock in stocks.items():
        amounts[ports[key]["unit"]] += stock
    return {unit: str(value) for unit, value in amounts.items()}


def clear(plugin, values):
    """Each input has one source. All claims against a source compete in one E08 settlement."""
    ports, links = plugin["ports"], plugin["links"]
    stocks, requests = inspect(ports, values)
    signals = {dst: values[src] for dst, src in links.items() if dst not in requests}
    targets = sorted(requests)
    sources = sorted({links[key] for key in targets})
    changes = dict.fromkeys(stocks, Fraction(0))
    transfers = []
    if targets:
        claims = [
            Request(sources.index(links[key]), i, 0, requests[key]) for i, key in enumerate(targets)
        ]
        _, _, rows = settle(
            [stocks[key] for key in sources],
            [stocks[key] for key in targets],
            max(ports[key]["capacity"] for key in targets),
            claims,
        )
        for row in rows:
            src = sources[row.request.cell]
            dst = targets[row.request.agent]
            changes[src] -= row.accepted
            changes[dst] += row.accepted
            transfers.append(
                {
                    "source": src,
                    "target": dst,
                    "unit": ports[src]["unit"],
                    "requested": str(row.request.amount),
                    "accepted": str(row.accepted),
                }
            )
    expected = {key: stock + changes[key] for key, stock in stocks.items()}
    return signals, changes, expected, transfers
