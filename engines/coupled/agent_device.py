"""Exact integer shares on a selected accelerator, with host-side settlement checks."""

import json
import subprocess

from runtime.plan import encode, integer, require, unique

from .ledger import Transfer


class IntegerAllocator:
    def __init__(self, binary, backend):
        require(backend in ("metal", "cuda", "rocm"), "unknown agent backend")
        self.backend = backend
        self.worker = binary / f"biosphere-agent-{backend}"
        self.placement = None

    def __call__(self, field, stores, capacity, requests, pool):
        require(pool is None and self.placement is None, "expected a single synchronous group")
        groups = [[] for _ in field]
        reserved = list(stores)
        for r in requests:
            reserved[r.agent] += r.amount
            require(reserved[r.agent] <= capacity, "unreserved demand")
            groups[r.cell].append(r)
        # The caller already sorted by stable agent and request ID. Keep that
        # order within each source even when claims for sources interleave.
        packed = [[v, [r.amount for r in group]] for v, group in zip(field, groups, strict=True)]
        p = subprocess.run(
            [self.worker],
            input=encode(packed),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        require(p.returncode == 0, p.stderr[-512:].strip() or "agent device failed")
        report = json.loads(p.stdout, object_pairs_hook=unique)
        placement = report["placement"]
        grants = report["grants"]
        require(
            placement["backend"] == self.backend
            and placement["operation"] == "agent.integer_shares.v1"
            and placement["dispatches"] == (2 if requests else 0)
            and placement["device_buffer_bytes"] == 64 * len(requests)
            and placement["device"]
            and isinstance(grants, list)
            and len(grants) == len(requests),
            "invalid agent allocation result",
        )
        remaining = list(field)
        balances = list(stores)
        accepted = {}
        offset = 0
        for source, group in enumerate(groups):
            total = sum(r.amount for r in group)
            spent = min(total, field[source])
            winners = []
            others = []
            for r in group:
                value = integer(grants[offset], 0, r.amount)
                offset += 1
                lower, remainder = divmod(spent * r.amount, total or 1)
                require(
                    value == lower or (remainder and value == lower + 1), "invalid integer share"
                )
                rank = (-remainder, r.agent, r.port)
                (winners if value > lower else others).append(rank)
                remaining[source] -= value
                balances[r.agent] += value
                accepted[r.port] = value
            require(remaining[source] == field[source] - spent, "device clearing residual")
            require(
                not winners or not others or max(winners) < min(others),
                "incorrect remainder priority",
            )
        self.placement = placement
        return tuple(remaining), tuple(balances), [Transfer(r, accepted[r.port]) for r in requests]
