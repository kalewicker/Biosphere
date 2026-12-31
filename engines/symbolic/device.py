"""SUB12 bounded preorder matching, cached by immutable arena index."""

import json
import select
import subprocess

from runtime.plan import encode, integer, require, unique

from .reducer import reduce, validate, variable


def compile_patterns(doc):
    symbols = {op: i for i, op in enumerate(sorted(doc["symbols"]), 1)}

    def compile_rule(pattern):
        bindings = {}
        rows = []

        def visit(term, parent, slot):
            index = len(rows)
            if variable(term):
                first = bindings.setdefault(term, index)
                rows.append([parent, slot, 0 if first == index else 129 + first])
            else:
                rows.append([parent, slot, symbols[term[0]]])
                for k, arg in enumerate(term[1:]):
                    visit(arg, index, k)

        visit(pattern, 0, 0)
        return rows

    return symbols, [compile_rule(rule["left"]) for rule in doc["rules"]]


def buffer_bytes(patterns, nodes, added):
    stride = 2 + max(map(len, patterns), default=0)
    return 4 * (
        5 + len(patterns) + 3 * sum(map(len, patterns)) + 10 * nodes + stride * min(128, added)
    )


class Matcher:
    def __init__(self, doc, process, backend):
        self.symbols, self.patterns = compile_patterns(doc)
        self.process = process
        self.info = self.receive()
        require(
            self.info["backend"] == backend
            and self.info["operation"] == "symbolic.match.v1"
            and self.info["device"]
            and self.info["runtime"]
            and integer(self.info["group_width"]),
            "Invalid symbolic worker",
        )
        self.send(self.patterns)
        self.cache = []
        self.peak = self.dispatches = 0

    def send(self, rows):
        self.process.stdin.write((encode(rows) + "\n").encode())
        self.process.stdin.flush()

    def receive(self):
        require(select.select([self.process.stdout], [], [], 30)[0], "Symbolic worker timeout")
        line = self.process.stdout.readline(1024 * 1024)
        require(line.endswith(b"\n"), "Missing or oversized match response")
        return json.loads(line, object_pairs_hook=unique)

    def lookup(self, nodes, index):
        if index >= len(self.cache):
            added = nodes[len(self.cache) :]
            self.send([[self.symbols[node.symbol], *node.children] for node in added])
            reply = self.receive()
            size = buffer_bytes(self.patterns, len(nodes), len(added))
            self.dispatches += (len(added) + 127) // 128
            require(
                reply["device_buffer_bytes"] == size
                and reply["dispatches"] == self.dispatches
                and len(reply["matches"]) == len(added),
                "Invalid symbolic match receipt",
            )
            self.peak = max(self.peak, size)
            for winner, failed in reply["matches"]:
                integer(winner, 0, len(self.patterns))
                integer(failed, winner, sum(map(len, self.patterns[:winner])))
                self.cache.append((winner, failed))
        return self.cache[index]

    def placement(self):
        return {
            **self.info,
            "dispatches": self.dispatches,
            "device_buffer_bytes": self.peak,
            "matched_nodes": len(self.cache),
        }


def execute(doc, previous, worker, backend):
    validate(doc)
    with subprocess.Popen([worker], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            matcher = Matcher(doc, process, backend)
            result = reduce(doc, previous, matcher)
            process.stdin.close()
            require(process.wait(timeout=10) == 0, "Symbolic worker failed")
            return {**result, "placement": matcher.placement()}
        finally:
            if process.poll() is None:
                process.kill()
