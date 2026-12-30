"""Exact proportional clearing for a field-to-particle exchange."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as Q


@dataclass(frozen=True)
class Request:
    cell: int
    agent: int
    port: int
    amount: Q


@dataclass(frozen=True)
class Transfer:
    request: Request
    accepted: Q


def require(ok, message):
    if not ok:
        raise ValueError(message)


def allocate(item):
    request, available, demand = item
    ratio = min(Q(1), Q(available, demand)) if demand else Q(0)
    return Transfer(request, request.amount * ratio)


def commit(field, stores, capacity, requests, transfers):
    """Build new balances only from validated acceptances. Never mutate inputs."""
    expected = {(r.agent, r.port): r for r in requests}
    require(len(expected) == len(requests), "duplicate request")
    totals = defaultdict(int)
    for r in requests:
        totals[r.cell] += r.amount
    remaining, balances = list(field), list(stores)
    for row in transfers:
        r = row.request
        require(expected.pop((r.agent, r.port), None) == r, "unknown or duplicate transfer")
        require(0 <= row.accepted <= r.amount, "unaccepted spend")
        total = totals[r.cell]
        require(
            row.accepted * total == r.amount * min(total, field[r.cell]), "nonproportional credit"
        )
        remaining[r.cell] -= row.accepted
        balances[r.agent] += row.accepted
    require(not expected, "missing transfer")
    require(all(v >= 0 for v in remaining), "field overdraft")
    require(all(0 <= v <= capacity for v in balances), "store outside capacity")
    require(sum(field) - sum(remaining) == sum(balances) - sum(stores), "transfer residual")
    return tuple(remaining), tuple(balances)


def settle(field, stores, capacity, requests, pool=None):
    require(
        all(type(v) in (int, Q) and v >= 0 for v in (*field, *stores, capacity)), "invalid stock"
    )
    requests = tuple(requests)
    groups = defaultdict(int)
    demand = defaultdict(int)
    for r in requests:
        require(
            type(r.cell) is int
            and 0 <= r.cell < len(field)
            and type(r.agent) is int
            and 0 <= r.agent < len(stores)
            and type(r.port) is int
            and r.port >= 0
            and type(r.amount) in (int, Q)
            and r.amount >= 0,
            "invalid request",
        )
        groups[r.cell] += r.amount
        demand[r.agent] += r.amount
    require(len({(r.agent, r.port) for r in requests}) == len(requests), "duplicate request")
    # Reserve receiver capacity across all ports before clearing any cell.
    require(all(stores[i] + v <= capacity for i, v in demand.items()), "unreserved demand")
    work = [(r, field[r.cell], groups[r.cell]) for r in requests]
    accepted = pool.map(allocate, work) if pool else map(allocate, work)
    rows = sorted(accepted, key=lambda t: (t.request.agent, t.request.port))
    remaining, balances = commit(field, stores, capacity, requests, rows)
    return remaining, balances, rows


def spend(stock, amount):
    require(0 <= amount <= stock, "unaccepted spend")
    return stock - amount


def settle_units(field, stores, capacity, requests, pool=None):
    """Round exact shares per source. Agent and port ranks must be stable IDs."""
    requests = tuple(requests)
    require(
        all(type(v) is int for v in (*field, *stores, capacity))
        and all(type(r.amount) is int for r in requests),
        "integer stock and requests required",
    )
    # Validate reservations and the unrounded exchange with the rational ledger.
    left, _, shares = settle(field, stores, capacity, requests, pool)
    amounts = []
    fractions = defaultdict(list)
    unassigned = [int(v - after) for v, after in zip(field, left, strict=True)]
    for i, row in enumerate(shares):
        r = row.request
        units = int(row.accepted)
        amounts.append(units)
        unassigned[r.cell] -= units
        fractions[r.cell].append((units - row.accepted, r.agent, r.port, i))
    for source, group in fractions.items():
        extra = unassigned[source]
        require(0 <= extra <= len(group), "invalid integer remainder")
        for _, _, _, i in sorted(group)[:extra]:
            amounts[i] += 1
    remaining, balances = list(field), list(stores)
    rows = []
    for row, amount in zip(shares, amounts, strict=True):
        r = row.request
        require(0 <= amount <= r.amount, "invalid integer transfer")
        remaining[r.cell] -= amount
        balances[r.agent] += amount
        rows.append(Transfer(r, amount))
    require(
        tuple(remaining) == left and all(0 <= v <= capacity for v in balances),
        "integer clearing residual",
    )
    return tuple(remaining), tuple(balances), rows
