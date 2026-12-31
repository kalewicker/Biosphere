"""SUB07 two-pass device reservations. Products remain in the checked host ledger."""

import json
import subprocess

from runtime.plan import encode, integer, require, unique


def buffer_bytes(model):
    n, m = len(model["order"]), len(model["stocks"])
    return 4 * (2 + 4 * n + 2 * m + 3 * n * m)


class Reservation:
    def __init__(self, binary, backend):
        require(backend in ("metal", "cuda", "rocm"), "unknown token backend")
        self.worker = binary / f"biosphere-token-{backend}"
        self.backend = backend
        self.placement = None

    def __call__(self, model, counts, requests):
        order = model["order"]
        require(
            isinstance(requests, dict) and requests.keys() <= model["transitions"].keys(),
            "unknown transition",
        )
        stocks = sorted(model["stocks"])
        rows = []
        for key in order:
            rule = model["transitions"][key]
            rows.append(
                [integer(requests.get(key, 0), 0)]
                + [
                    rule.get(field, {}).get(stock, 0)
                    for stock in stocks
                    for field in ("consume", "at_least", "below")
                ]
            )
        p = subprocess.run(
            [self.worker],
            input=encode([[counts.get(t, 0) for t in stocks], rows]),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        require(p.returncode == 0, p.stderr[-512:].strip() or "token device failed")
        report = json.loads(p.stdout, object_pairs_hook=unique)
        place = report["placement"]
        require(
            place["backend"] == self.backend
            and place["operation"] == "token.reserve.v1"
            and place["dispatches"] == 2
            and place["device_buffer_bytes"] == buffer_bytes(model)
            and place["device"]
            and place["runtime"]
            and integer(place["group_width"]),
            "invalid token placement",
        )
        self.placement = place
        decisions = {}
        for key, row, (enabled, n) in zip(order, rows, report["decisions"], strict=True):
            require(type(enabled) is bool, "invalid device predicate")
            decisions[key] = {
                "requested": row[0],
                "enabled": enabled,
                "accepted": integer(n, 0, row[0]),
            }
        return decisions
