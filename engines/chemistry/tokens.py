"""SUB07 exact, ordered batches of abstract token transitions."""

import json
from copy import deepcopy

from runtime.plan import MIB, digest, encode, integer, name, read, require, unique

VERSION = "biosphere.tokens.v1"
MAX_COUNT = 2**63 - 1


def vector(values, stocks, *, signed=False):
    require(isinstance(values, dict) and values.keys() <= stocks.keys(), "undeclared token")
    for n in values.values():
        integer(n, -(2**31) if signed else 1)
        require(n != 0, "omit zero coefficients")
    return values


def dot(row, stocks):
    return sum(weight * stocks.get(key, 0) for key, weight in row.items())


class TokenGame:
    def __init__(self, model):
        require(
            isinstance(model, dict)
            and model.keys() - {"conserved"} == {"stocks", "slots", "transitions", "order"}
            and len(encode(model)) <= 256 * 1024,
            "invalid token model",
        )
        self._model = deepcopy(model)
        stocks = self._model["stocks"]
        require(
            isinstance(stocks, dict) and 1 <= len(stocks) <= 128, "expected 1 to 128 stock schemas"
        )
        slots = integer(model["slots"], 1, len(stocks))
        self._counts = {}
        for key, spec in stocks.items():
            name(key)
            require(
                isinstance(spec, dict) and spec.keys() - {"initial"} == {"capacity"},
                "invalid stock schema",
            )
            cap = integer(spec["capacity"], 1, MAX_COUNT)
            # Omitting initial defers slot allocation until the first accepted product.
            if "initial" in spec:
                self._counts[key] = integer(spec["initial"], 0, cap)
        require(len(self._counts) <= slots, "initial token slots exhausted")
        self._rows = self._model.setdefault("conserved", {})
        require(
            isinstance(self._rows, dict) and len(self._rows) <= 32, "invalid conservation matrix"
        )
        for key, row in self._rows.items():
            name(key)
            require(vector(row, stocks, signed=True), "empty conservation row")
        self._totals = self._measure(self._counts)
        rules = self._model["transitions"]
        self._order = self._model["order"]
        require(
            isinstance(rules, dict)
            and 1 <= len(rules) <= 128
            and isinstance(self._order, list)
            and len(self._order) == len(rules)
            and all(name(k) for k in self._order)
            and set(self._order) == rules.keys(),
            "expected each transition exactly once in order",
        )
        self._incidence = {k: [] for k in stocks}
        self._columns = {}
        for key in self._order:
            rule = rules[key]
            require(
                isinstance(rule, dict)
                and rule.keys() - {"at_least", "below"} == {"consume", "produce"},
                "invalid transition",
            )
            for values in rule.values():
                vector(values, stocks)
            take, give = rule["consume"], rule["produce"]
            require(take or give, "empty transition")
            lower, upper = rule.get("at_least", {}), rule.get("below", {})
            for token in take.keys() | lower.keys() | upper.keys():
                minimum = max(take.get(token, 0), lower.get(token, 0))
                require(
                    minimum < upper.get(token, MAX_COUNT + 1)
                    and minimum <= stocks[token]["capacity"],
                    "impossible enabling predicate",
                )
                self._incidence[token].append(key)
            column = {k: give.get(k, 0) - take.get(k, 0) for k in sorted(take.keys() | give.keys())}
            for label, row in self._rows.items():
                require(dot(row, column) == 0, f"{key} violates conservation row {label}")
            self._columns[key] = column
        self._tick = 0
        self._enabled = {k: self._test(k, self._counts) for k in self._order}
        self._model_id = digest(self._model)

    def _measure(self, counts):
        return {k: dot(row, counts) for k, row in self._rows.items()}

    def _test(self, key, counts):
        rule = self._model["transitions"][key]
        return all(
            counts.get(k, 0) >= n
            for field in ("consume", "at_least")
            for k, n in rule.get(field, {}).items()
        ) and all(counts.get(k, 0) < n for k, n in rule.get("below", {}).items())

    def _state(self):
        return {"tick": self._tick, "counts": self._counts, "enabled": self._enabled}

    def snapshot(self):
        body = {"schema": VERSION, "model": self._model, "state": self._state()}
        return deepcopy(dict(body, sha256=digest(body)))

    @classmethod
    def restore(cls, checkpoint, expected=None):
        require(
            isinstance(checkpoint, dict)
            and checkpoint.get("schema") == VERSION
            and (expected is None or expected == checkpoint.get("sha256")),
            "invalid token checkpoint",
        )
        require(
            checkpoint.keys() == {"schema", "model", "state", "sha256"}
            and isinstance(checkpoint["state"], dict)
            and checkpoint["state"].keys() == {"tick", "counts", "enabled"},
            "invalid token checkpoint fields",
        )
        game = cls(checkpoint["model"])
        state = checkpoint["state"]
        counts = state["counts"]
        stocks = game._model["stocks"]
        require(
            isinstance(counts, dict)
            and game._counts.keys() <= counts.keys() <= stocks.keys()
            and len(counts) <= game._model["slots"],
            "invalid restored token slots",
        )
        for key, n in counts.items():
            integer(n, 0, stocks[key]["capacity"])
        require(game._measure(counts) == game._totals, "restored conservation mismatch")
        game._tick = integer(state["tick"], 0)
        if game._tick == 0:
            require(counts == game._counts, "changed initial stocks")
        game._counts = counts.copy()
        game._enabled = {k: game._test(k, counts) for k in game._order}
        require(encode(game.snapshot()) == encode(checkpoint), "token checkpoint mismatch")
        return game

    def _reserve(self, requests):
        require(
            isinstance(requests, dict) and requests.keys() <= self._columns.keys(),
            "unknown transition",
        )
        free = self._counts.copy()
        decisions = {}
        for key in self._order:
            wanted = integer(requests.get(key, 0), 0)
            take = self._model["transitions"][key]["consume"]
            accepted = wanted if self._enabled[key] else 0
            for token, n in take.items():
                accepted = min(accepted, free.get(token, 0) // n)
            if accepted:
                for token, n in take.items():
                    free[token] -= n * accepted
            decisions[key] = {
                "requested": wanted,
                "enabled": self._enabled[key],
                "accepted": accepted,
            }
        return decisions

    def _projection(self, decisions):
        expected = self._counts.copy()
        entries = 0
        for key, decision in decisions.items():
            copies = decision["accepted"]
            if copies:
                rule = self._model["transitions"][key]
                entries += len(rule["consume"]) + len(rule["produce"])
                for token, delta in self._columns[key].items():
                    expected[token] = expected.get(token, 0) + copies * delta
        require(len(expected) <= self._model["slots"], "generated token slots exhausted")
        for key, n in expected.items():
            require(0 <= n <= self._model["stocks"][key]["capacity"], "token capacity exceeded")
        require(entries <= 8192, "token ledger capacity exceeded")
        return expected, entries

    def prepare(self, requests, reserve=None):
        """Freeze eligibility and reserve gross inputs before creating any output posting."""
        tick = integer(self._tick + 1)
        decisions = (
            self._reserve(requests)
            if reserve is None
            else reserve(self._model, self._counts, requests)
        )
        _, entries = self._projection(decisions)
        postings = []
        for key, d in decisions.items():
            if d["accepted"]:
                rule = self._model["transitions"][key]
                for field, sign in (("consume", -1), ("produce", 1)):
                    for token, n in sorted(rule[field].items()):
                        postings.append(
                            {
                                "transition": key,
                                "side": field,
                                "token": token,
                                "delta": sign * n * d["accepted"],
                            }
                        )
        require(len(postings) == entries, "ledger reservation mismatch")
        return {
            "model": self._model_id,
            "before": digest(self._state()),
            "tick": tick,
            "decisions": decisions,
            "postings": postings,
        }

    def commit(self, requests, batch):
        """Independently reconcile gross postings with the reserved signed matrix product."""
        require(
            isinstance(batch, dict)
            and batch.keys() == {"model", "before", "tick", "decisions", "postings"}
            and batch["model"] == self._model_id
            and batch["before"] == digest(self._state())
            and integer(batch["tick"]) == self._tick + 1,
            "stale token batch",
        )
        decisions = self._reserve(requests)
        require(encode(batch["decisions"]) == encode(decisions), "reservation mismatch")
        expected, _ = self._projection(decisions)
        gross = {}
        for key, decision in decisions.items():
            copies = decision["accepted"]
            if not copies:
                continue
            rule = self._model["transitions"][key]
            for side, sign in (("consume", -1), ("produce", 1)):
                for token, n in rule[side].items():
                    gross[key, side, token] = sign * n * copies
        counts = self._counts.copy()
        require(isinstance(batch["postings"], list), "invalid token ledger")
        for row in batch["postings"]:
            require(
                isinstance(row, dict)
                and row.keys() == {"transition", "side", "token", "delta"}
                and type(row["delta"]) is int
                and all(isinstance(row[k], str) for k in ("transition", "side", "token")),
                "invalid posting",
            )
            token = row["token"]
            require(
                gross.pop((row["transition"], row["side"], token), None) == row["delta"],
                "duplicate or incorrect ledger posting",
            )
            counts[token] = counts.get(token, 0) + row["delta"]
        require(not gross and counts == expected, "incomplete token ledger")
        totals = self._measure(counts)
        require(totals == self._totals, "token conservation failure")
        changed = sorted(k for k, n in counts.items() if n != self._counts.get(k, 0))
        dirty = {key for k in changed for key in self._incidence[k]}
        enabled = self._enabled.copy()
        for key in dirty:
            enabled[key] = self._test(key, counts)
        receipt = deepcopy(batch)
        receipt.update(
            changed=changed,
            generated=sorted(counts.keys() - self._counts.keys()),
            reevaluated=sorted(dirty),
            conserved=totals,
            net={k: counts[k] - self._counts.get(k, 0) for k in changed},
        )
        self._counts, self._enabled, self._tick = counts, enabled, batch["tick"]
        return receipt

    def step(self, requests):
        return self.commit(requests, self.prepare(requests))


def run(source, previous, reserve=None):
    doc = json.loads(read(source), object_pairs_hook=unique)
    require(
        isinstance(doc, dict)
        and doc.keys() == ({"model", "requests"} if previous is None else {"requests"}),
        "expected token requests",
    )
    game = (
        TokenGame(doc["model"])
        if previous is None
        else TokenGame.restore(json.loads(read(previous), object_pairs_hook=unique)["checkpoint"])
    )
    requests = doc["requests"]
    receipt = game.commit(requests, game.prepare(requests, reserve))
    result = {"receipt": receipt, "checkpoint": game.snapshot()}
    if reserve is not None:
        result["placement"] = reserve.placement
    require(len(json.dumps(result, indent=2)) + 1 <= 4 * MIB, "token result exceeds 4 MiB")
    return result
