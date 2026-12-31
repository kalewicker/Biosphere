"""Sorted first-order terms. Node identity is local to one immutable arena."""

from dataclasses import dataclass

from runtime.plan import digest, encode, integer, name, require

CAPS = {"reductions": 4096, "work": 2000000, "nodes": 16384, "depth": 64, "occurrences": 1000000}


class Stop(Exception):
    """A bounded proposal did not commit."""


@dataclass(frozen=True)
class Node:
    symbol: str
    children: tuple
    depth: int
    occurrences: int


def variable(term):
    return isinstance(term, str) and term.startswith("$")


def validate(doc):
    require(
        isinstance(doc, dict) and doc.keys() == {"symbols", "rules", "initial", "limits"},
        "Expected symbolic model",
    )
    limits = doc["limits"]
    require(isinstance(limits, dict) and limits.keys() == CAPS.keys(), "Expected symbolic limits")
    for k, cap in CAPS.items():
        integer(limits[k], 1, cap)
    symbols = doc["symbols"]
    require(isinstance(symbols, dict) and 1 <= len(symbols) <= 128, "Expected symbol table")
    for key, sig in symbols.items():
        name(key)
        require(
            isinstance(sig, list) and 1 <= len(sig) <= 9,
            "Signature must list argument sorts then result sort",
        )
        for sort in sig:
            name(sort)
    size = 0

    def check(term, scope, bind=False, expected=None, depth=1):
        nonlocal size
        size += 1
        require(size <= 4096 and depth <= 64, "Source term budget exceeded")
        if variable(term):
            name(term[1:])
            if bind and expected:
                scope.setdefault(term, expected)
            require(term in scope, "Unbound variable")
            sort = scope[term]
        else:
            require(
                isinstance(term, list) and term and isinstance(term[0], str) and term[0] in symbols,
                "Unknown symbol",
            )
            sig = symbols[term[0]]
            require(len(sig) == len(term), "Arity mismatch")
            for child, arg in zip(term[1:], sig[:-1], strict=True):
                check(child, scope, bind, arg, depth + 1)
            sort = sig[-1]
        require(expected is None or sort == expected, "Sort mismatch")
        return sort

    check(doc["initial"], {})
    rules = doc["rules"]
    require(isinstance(rules, list) and len(rules) <= 128, "Invalid rule list")
    ids = set()
    for rule in rules:
        require(isinstance(rule, dict) and rule.keys() == {"id", "left", "right"}, "Invalid rule")
        key = name(rule["id"])
        require(key not in ids, "Duplicate rule")
        ids.add(key)
        scope = {}
        result = check(rule["left"], scope, True)
        check(rule["right"], scope, False, result)
    return doc


class Arena:
    def __init__(self, doc, matcher=None):
        self.matcher = matcher
        self.limits = doc["limits"]
        self.rules = doc["rules"]
        self.nodes = []
        self.ids = {}
        self.work = 0
        self.trace = []
        try:
            self.root = self.build(doc["initial"], {}, initial=True)
        except Stop as exc:
            raise ValueError(f"Initial term exceeds {exc}") from exc

    def estimate(self):
        # At most eight child IDs per row, 63 path indices per rewrite.
        return {
            "initial_nodes": len(self.nodes),
            "initial_occurrences": self.nodes[self.root].occurrences,
            "limits": dict(self.limits),
            "compact_report_bytes_bound": 4096
            + 128 * self.limits["nodes"]
            + 384 * self.limits["reductions"],
        }

    def charge(self):
        if self.work == self.limits["work"]:
            raise Stop("work")
        self.work += 1

    def intern(self, op, children):
        key = (op, children)
        if key in self.ids:
            return self.ids[key]
        depth = 1 + max((self.nodes[i].depth for i in children), default=0)
        count = 1 + sum(self.nodes[i].occurrences for i in children)
        for field, value in (
            ("depth", depth),
            ("occurrences", count),
            ("nodes", len(self.nodes) + 1),
        ):
            if value > self.limits[field]:
                raise Stop(field)
        index = len(self.nodes)
        self.nodes.append(Node(op, children, depth, count))
        self.ids[key] = index
        return index

    def build(self, term, scope, initial=False):
        if not initial:
            self.charge()
        if variable(term):
            return scope[term]
        return self.intern(term[0], tuple(self.build(child, scope, initial) for child in term[1:]))

    def match(self, pattern, index, scope):
        self.charge()
        if variable(pattern):
            return scope.setdefault(pattern, index) == index
        node = self.nodes[index]
        return pattern[0] == node.symbol and all(
            self.match(p, i, scope) for p, i in zip(pattern[1:], node.children, strict=True)
        )

    def find(self, index, path):
        self.charge()
        rules = self.rules
        if self.matcher is not None:
            # Failed probes consume exactly the CPU preorder prefix. A selected
            # pattern is walked once here to bind variables and charge its work.
            winner, failed = self.matcher.lookup(self.nodes, index)
            remaining = self.limits["work"] - self.work
            self.work += min(failed, remaining)
            if failed > remaining:
                raise Stop("work")
            rules = self.rules[winner : winner + 1]
        for rule in rules:
            scope = {}
            if self.match(rule["left"], index, scope):
                return rule, scope, index, path
            require(self.matcher is None, "Selected symbolic pattern did not match")
        for pos, child in enumerate(self.nodes[index].children):
            result = self.find(child, (*path, pos))
            if result:
                return result
        return None

    def replace(self, index, path, replacement):
        if not path:
            return replacement
        node = self.nodes[index]
        children = list(node.children)
        children[path[0]] = self.replace(children[path[0]], path[1:], replacement)
        self.charge()
        return self.intern(node.symbol, tuple(children))

    def advance(self):
        pending = None
        mark = len(self.nodes)
        try:
            choice = self.find(self.root, ())
            if choice is None:
                return "normal", None
            rule, scope, index, path = choice
            pending = {"rule": rule["id"], "path": list(path), "redex": index, "before": self.root}
            replacement = self.build(rule["right"], scope)
            new = self.replace(self.root, path, replacement)
        except Stop as exc:
            while len(self.nodes) > mark:
                node = self.nodes.pop()
                del self.ids[node.symbol, node.children]
            return str(exc), pending
        self.trace.append(dict(pending, after=new, replacement=replacement, work=self.work))
        self.root = new
        return None, None

    def run(self, doc):
        reason = "reductions"
        pending = None
        while len(self.trace) < self.limits["reductions"]:
            reason, pending = self.advance()
            if reason:
                break
        reason = reason or "reductions"
        state = {"root": self.root, "nodes": [[n.symbol, *n.children] for n in self.nodes]}
        root = self.nodes[self.root]
        return {
            "format": "biosphere.symbolic.v1",
            "model": digest({k: v for k, v in doc.items() if k != "limits"}),
            "limits": dict(self.limits),
            "reason": reason,
            "normal": reason == "normal",
            "reductions": len(self.trace),
            "work": self.work,
            "pending": pending,
            "trace": self.trace,
            "depth": root.depth,
            "occurrences": root.occurrences,
            "state": state,
            "state_sha256": digest(state),
        }


def reduce(doc, previous=None, matcher=None):
    validate(doc)
    if previous is not None:
        old = dict(doc, limits=previous["limits"])
        expected = Arena(validate(old)).run(old)
        require(encode(expected) == encode(previous), "Changed symbolic checkpoint")
        require(
            all(doc["limits"][k] >= v for k, v in old["limits"].items()), "Cannot shrink limits"
        )
    arena = Arena(doc, matcher)
    if previous is not None:
        # Restart at the last commit. An interrupted search has no state effect.
        for row in previous["state"]["nodes"]:
            arena.intern(row[0], tuple(row[1:]))
        arena.root = previous["state"]["root"]
        arena.trace = list(previous["trace"])
        arena.work = arena.trace[-1]["work"] if arena.trace else 0
    return arena.run(doc)
