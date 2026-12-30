"""RUL09. Exercise each emitted opcode, including signed and modular variants."""

import hashlib
import json
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

if not __debug__:
    raise RuntimeError("run with assertions enabled")

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(sys.argv[1]).resolve()
TARGET = sys.argv[2]
OUTPUT = Path(sys.argv[3])
EMIT = "/emit/next.alive"
A = {"var": "alive"}
N = {"var": "n"}
MAX = 2**32 - 1
LOW = -(2**31)
HIGH = 2**31 - 1


def signed(x):
    return {"i32": x}


def eq(x, y):
    return {"eq": [x, y]}


def fixtures():
    # Each row names a particular destination register by source path. The
    # oracle only sees the nine raw bits, never the compiled truth vector.
    def center(mask):
        return bool(mask & 16)

    def count(mask):
        return (mask & ~16).bit_count()

    yield "literal.bool", 0, EMIT, True, lambda _: True
    yield (
        "literal.i32",
        0,
        EMIT + "/eq/0",
        eq(signed(LOW), {"select": [A, signed(LOW), signed(0)]}),
        center,
    )
    yield "literal.u32", 0, EMIT + "/eq/0", eq({"u32": MAX}, {"select": [A, MAX, 0]}), center
    yield "self", 1, "/inputs/alive", A, center
    for index, bit in enumerate((0, 1, 2, 3, 5, 6, 7, 8)):
        yield (
            f"neighbor.{index}",
            1,
            "/inputs/site",
            {"var": "site"},
            lambda m, b=bit: bool(m & (1 << b)),
        )
    yield "count", 2, "/inputs/n", eq(N, 8), lambda m: count(m) == 8

    s = {"select": [A, signed(-7), signed(2)]}
    u = {"select": [A, MAX, 2]}

    def light(m):
        return count(m) < 4

    yield "eq.bool", 3, EMIT, eq(A, {"var": "site"}), lambda m: center(m) == bool(m & 256)
    yield "eq.i32", 3, EMIT, eq(s, signed(-7)), center
    yield "eq.u32", 3, EMIT, eq(N, 4), lambda m: count(m) == 4
    yield "lt.i32", 4, EMIT, {"lt": [s, signed(0)]}, center
    yield "lt.u32", 4, EMIT, {"lt": [u, 3]}, lambda m: not center(m)
    few = {"lt": [N, 4]}
    yield "all", 5, EMIT, {"all": [A, few]}, lambda m: center(m) and light(m)
    yield "any", 6, EMIT, {"any": [A, few]}, lambda m: center(m) or light(m)
    yield "not", 7, EMIT, {"not": [A]}, lambda m: not center(m)
    yield "select.bool", 8, EMIT, {"select": [A, few, False]}, lambda m: center(m) and light(m)
    lhs = EMIT + "/eq/0"
    yield "select.i32", 8, lhs, eq(s, signed(-7)), center
    yield "select.u32", 8, lhs, eq(u, MAX), center
    for name, op, args, result in [
        ("add", 9, [s, signed(LOW + 7)], LOW),
        ("sub", 10, [s, signed(LOW + 3)], HIGH - 9),
        ("mul", 11, [s, signed(-3)], 21),
        ("add_mod", 9, [u, 1], 0),
        ("sub_mod", 10, [0, u], 1),
        ("mul_mod", 11, [u, MAX], 1),
        ("div", 12, [s, signed(2)], -3),
        ("min", 13, [s, signed(-2)], -7),
        ("max", 14, [s, signed(0)], 0),
        ("abs", 15, [s], 7),
    ]:
        modular = name.endswith("_mod")
        yield (
            name + (".u32" if modular else ".i32"),
            op,
            lhs,
            eq({name: args}, result if modular else signed(result)),
            center,
        )
    yield "div.negative", 12, lhs, eq({"div": [s, signed(-2)]}, signed(3)), center
    for name, op, args, result in [
        ("div", 12, [u, 2], HIGH),
        ("min", 13, [u, 4], 4),
        ("max", 14, [u, 4], MAX),
        ("abs", 15, [u], MAX),
    ]:
        yield name + ".u32", op, lhs, eq({name: args}, result), center


def sdk(*args, error=None):
    p = subprocess.run([CLI, "sdk", *args], capture_output=True, timeout=25, check=False)
    if error:
        assert p.returncode > 0 and not p.stdout and error in p.stderr.decode(), (
            args,
            error,
            p.stderr,
        )
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True))
    return path


def grid():
    cells = []
    for m in range(512):
        for j in range(9):
            if m & (1 << j):
                cells.append([3 * (m % 32) + j % 3, 3 * (m // 32) + j // 3])
    return {
        "schema": "binary-world.v1",
        "width": 96,
        "height": 48,
        "steps": 2,
        "cells": cells,
        "boundary": "fixed_zero",
    }


def reference_masks(spec, bits):
    w, h = spec["width"], spec["height"]
    for y in range(h):
        for x in range(w):
            yield sum(
                1 << j
                for j in range(9)
                if 0 <= (xx := x + j % 3 - 1) < w
                and 0 <= (yy := y + j // 3 - 1) < h
                and bits[yy * w + xx] == "1"
            )


def check(folder, world, name, op, path, expr, oracle):
    template = (ROOT / "sdk/templates/local.yaml").read_text().split("emit:")[0]
    index = int(name[-1]) if name.startswith("neighbor.") else 7
    source = folder / "rule.yaml"
    artifact = folder / "valid.json"
    bad = folder / "bad.json"

    def rule(limit, expression=expr):
        return (
            template
            + "  site: {read: neighbors.alive, type: bool, index: "
            + str(index)
            + "}\n"
            + "emit:\n  next.alive: "
            + json.dumps(expression, sort_keys=True)
            + "\n"
            + f"limits: {{instructions: {limit}, emits: 1}}\n"
        )

    source.write_text(rule(64))
    size = sdk("compile", source)["budget"]["registers"]
    source.write_text(rule(size))
    program = sdk("compile", source)
    assert program["opcode_version"] == "lattice.local.v1"
    i = program["paths"].index(path)
    assert program["instructions"][i][0] == op, (name, i)
    truth = "".join(str(int(oracle(m))) for m in range(512))
    assert truth == program["truth"], name
    write(artifact, program)
    before = (artifact.read_bytes(), world.read_bytes())
    valid = sdk("execute", artifact, world, TARGET)
    assert valid["backend"] == TARGET and valid["kernel"] == "local_step"
    assert valid["instruction_limit"] == size and valid["checked_writes"] == 9216
    spec = json.loads(world.read_bytes())
    initial = ["0"] * (96 * 48)
    for x, y in spec["cells"]:
        initial[y * 96 + x] = "1"
    bits = "".join(initial)
    frames = [bits]
    for _ in range(2):
        bits = "".join(truth[m] for m in reference_masks(spec, bits))
        frames.append(bits)
    assert [row["bits"] for row in valid["frames"]] == frames, name

    # Malformed source must also fail without relying on a damaged artifact.
    if name == "literal.bool":
        broken = rule(64, 1)
        error = "next.alive must be bool"
    elif op == 0:
        broken = rule(64, signed(LOW - 1) if name == "literal.i32" else {"u32": MAX + 1})
        error = "invalid i32" if name == "literal.i32" else "invalid u32"
    elif op in (1, 2):
        if name.startswith("neighbor."):
            broken = rule(64).replace(f"index: {index}", "index: 8")
            error = "invalid Moore index"
        else:
            binding = path.split("/")[-1]
            broken = re.sub(
                "  " + binding + ": .*",
                "  " + binding + ": {read: neighbors.alive, index: 0, type: u32}",
                rule(64),
            )
            error = path + ": unknown binding"
    else:
        malformed = deepcopy(expr)
        operator = malformed if path == EMIT else malformed["eq"][0]
        args = operator[name.split(".")[0]]
        if op in (5, 6):
            args[-1] = 1
            error = path + ": operand type mismatch"
        elif name == "sub.i32":
            args[-1] = signed(LOW + 2)
            error = path + ": signed overflow at neighborhood 0"
        elif name == "mul.i32":
            args[-1] = signed(HIGH)
            error = path + ": signed overflow at neighborhood 0"
        else:
            args.append(True)
            error = path + ": wrong arity"
        broken = rule(64, malformed)
    source.write_text(broken)
    sdk("compile", source, error=error)

    # Mutate the selected instruction, leaving its opcode and all other
    # registers intact. Count has only reserved operand words.
    invalid = deepcopy(program)
    invalid["instructions"][i][1] ^= MAX
    sdk("execute", write(bad, invalid), world, TARGET, error=path + ": invalid instruction")
    truncated = dict(program, instructions=program["instructions"][:i])
    sdk("execute", write(bad, truncated), world, TARGET, error=path + ": missing instruction")
    if name == "self":
        oversized = dict(program, instructions=[program["instructions"][0]] * 65)
        sdk("execute", write(bad, oversized), world, TARGET, error="invalid instruction array")
    # Fail on this register specifically, including the very first read.
    reason = path + ": instruction budget exceeded"
    source.write_text(rule(i))
    sdk("compile", source, error=reason)
    exhausted = dict(program, source=rule(i))
    sdk("execute", write(bad, exhausted), world, TARGET, error=reason)
    assert before == (artifact.read_bytes(), world.read_bytes())
    assert sdk("execute", artifact, world, TARGET) == valid
    return {
        "name": name,
        "opcode": op,
        "register": i,
        "limit": size,
        "source_error": error,
        "exhaustion": reason,
        "program": valid["program_sha256"],
        "semantic": valid["semantic_sha256"],
        "frames": sha("".join(frames).encode()),
    }, valid


def main():
    cases = list(fixtures())
    header = (ROOT / "compute/common/local.h").read_text()
    codes = {int(n) for n in re.findall(r"case (\d+):", header)}
    assert codes == {c[1] for c in cases} == set(range(16))
    compiler = (
        (ROOT / "sdk/host/expression.cpp").read_text().split("unsigned> ops = {")[1].split("};")[0]
    )
    operators = {key: int(n) for key, n in re.findall(r'\{"(\w+)",\s*(\d+)\}', compiler)}
    assert operators == {name.split(".")[0]: op for name, op, *_ in cases if op >= 3}
    assert len({c[0] for c in cases}) == len(cases)
    worker = CLI.with_name("biosphere-life" + ("" if TARGET == "cpu" else "-" + TARGET))
    binary = sha(worker.read_bytes())
    runs = []
    placement = None
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        world = write(folder / "world.json", grid())
        for case in cases:
            row, receipt = check(folder, world, *case)
            actual = {
                k: receipt[k]
                for k in ("device", "architecture", "runtime", "backend", "kernel", "world_sha256")
            }
            assert placement is None or actual == placement
            placement = actual
            runs.append(row)
    assert sha(worker.read_bytes()) == binary
    if len(sys.argv) > 4:
        expected = json.loads(Path(sys.argv[4]).read_bytes())
        assert expected["cases"] == runs and expected["world_sha256"] == placement["world_sha256"]
    OUTPUT.write_text(
        json.dumps(
            {
                "schema": "biosphere.rul09.v1",
                **placement,
                "worker_sha256": binary,
                "neighborhoods": 512,
                "writes_per_run": 9216,
                "cases": runs,
            },
            indent=2,
        )
        + "\n"
    )
    print(TARGET, len(codes), "opcodes", len(runs), "fixtures")


if __name__ == "__main__":
    main()
