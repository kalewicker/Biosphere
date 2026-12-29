"""Studio's editable expression tree, checked by the native lattice compiler."""

import copy
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .builder import pointer, scalar_end
from .plan import encode, require

OUTPUT = ("emit", "next.alive")
DIRECTIONS = ("NW", "N", "NE", "W", "E", "SW", "S", "SE")


@dataclass(frozen=True)
class Node:
    path: tuple
    name: str
    value: object
    choices: tuple = ()
    operator: bool = False
    children: tuple = ()

    def expression(self):
        if self.operator:
            return {self.value: [c.expression() for c in self.children]}
        if self.name in ("var", "i32", "u32"):
            return {self.name: self.value}
        return self.value


def tree(expr, inputs, path=OUTPUT):
    if type(expr) is bool:
        return Node(path, "Boolean", expr, (False, True))
    if type(expr) is int:
        return Node(path, "Number", expr)
    key, value = next(iter(expr.items()))
    if key in ("var", "u32", "i32"):
        return Node((*path, key), key, value, tuple(inputs) if key == "var" else ())
    choices = (key,)
    for group in (
        ("any", "all"),
        ("eq", "lt"),
        ("add", "sub", "mul", "min", "max", "div"),
        ("add_mod", "sub_mod", "mul_mod"),
    ):
        if key in group:
            choices = group
    return Node(
        path,
        "Operator",
        key,
        choices,
        True,
        tuple(tree(arg, inputs, (*path, key, i)) for i, arg in enumerate(value)),
    )


def parse(engine, source):
    require(len(source.encode()) <= 16384, "Rule source exceeds 16 KiB")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "rule.yaml"
        file.write_bytes(source.encode())
        p = subprocess.run(
            [engine.cli, "draft-source", file], capture_output=True, timeout=10, check=False
        )
        require(not p.returncode, p.stderr.decode(errors="replace").strip()[:512])
        return json.loads(p.stdout)


def replace_token(source, parsed, node, value):
    """Preserve comments, white space and sibling expressions. Reject ambiguous aliases."""
    proposed = copy.deepcopy(parsed["document"])
    parent = proposed
    for key in node.path[:-1]:
        parent = parent[key]
    key = node.path[-1]
    raw = source.encode()
    offset = parsed["locations"][pointer(node.path)][0]
    if node.operator:
        require(value in node.choices, "Invalid operator")
        match = re.match(rb"(?:\{\s*)?", raw[offset:])
        offset += match.end()
        obj = parent[key]
        obj[value] = obj.pop(node.value)
        token = value
    else:
        require(type(value) is type(node.value), "Keep the operand type")
        parent[key] = value
        token = encode(value)
    end = scalar_end(raw, offset, node.value)
    return (raw[:offset] + token.encode() + raw[end:]).decode(), proposed


class Draft:
    def __init__(self, engine, source, expected=None):
        self.source = source
        self.parsed = parse(engine, source)
        doc = self.parsed["document"]
        if expected is not None:
            require(
                encode(doc) == encode(expected), "Ambiguous YAML edit. Edit the source directly."
            )
        self.program = None
        self.error = ""
        self.location = None
        self.problem = ""
        try:
            program = engine.compile(source)
        except ValueError as exc:
            self.error = str(exc).strip()
            for path in sorted(self.parsed["locations"], key=len, reverse=True):
                if path and path + ":" in self.error:
                    self.problem = path
                    self.location = self.parsed["locations"][path]
                    break
            return
        require(program["schema"] == "local-program.v1", "Expected a local lattice expression")
        self.bindings = []
        for name, binding in doc["inputs"].items():
            path = ("inputs", name)
            if "index" in binding:
                self.bindings.append(
                    Node((*path, "index"), name, binding["index"], tuple(range(8)))
                )
            else:
                self.bindings.append(
                    Node(path, name, "Moore count" if "count_true" in binding else "Center")
                )
        self.output = tree(doc["emit"]["next.alive"], doc["inputs"])
        # Compile the projection independently. Operand order and numeric profile
        # matter even if two different programs have the same binary outputs.
        rendered = dict(doc, emit={"next.alive": self.output.expression()})
        self.canonical = encode(rendered)
        rebuilt = engine.compile(self.canonical)
        require(
            all(rebuilt[k] == program[k] for k in ("id", "version", "semantic_sha256", "truth")),
            "Visual round trip changed the program",
        )
        self.program = program

    def changes(self, baseline):
        return [
            i
            for i, (a, b) in enumerate(zip(baseline["truth"], self.program["truth"], strict=True))
            if a != b
        ]

    def eligibility(self, baseline, highest, limit):
        if self.program["id"] != baseline["id"]:
            return "Keep the original rule ID"
        if self.parsed["document"]["limits"]["instructions"] > limit:
            return "Instruction limit exceeds original authority"
        if self.program["version"] <= highest:
            return f"Choose version {highest + 1} or higher"
        return ""
