"""Compile once, exhaust binary neighborhoods and compare required device streams."""

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if not __debug__:
    raise RuntimeError("run with assertions enabled")

cli = Path(sys.argv[1]).resolve()
target = sys.argv[2]
output = Path(sys.argv[3]).resolve()


def sdk(*args, error=None):
    proc = subprocess.run([cli, "sdk", *args], capture_output=True, timeout=20, check=False)
    if error is not None:
        assert proc.returncode and not proc.stdout and error in proc.stderr.decode(), (
            args,
            proc.stderr,
        )
        return
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def write(path, value):
    path.write_text(value if isinstance(value, str) else json.dumps(value))
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def positions(mask):
    for j in range(9):
        if mask & (1 << j):
            yield [mask % 32 * 3 + j % 3, mask // 32 * 3 + j // 3]


def truth(fn):
    return "".join(str(int(fn(mask))) for mask in range(512))


def check_program(source, expected):
    program = sdk("compile", source)
    assert program["truth"] == expected
    n = program["budget"]["instructions"]
    assert (
        n
        == len(program["locations"])
        == len(program["paths"])
        == len(program["types"])
        == len(program["instructions"])
        <= 64
    )
    assert program["source"] == source.read_text()
    assert program["types"][-1] == "bool"
    write(compiled, program)
    baseline = sha(compiled)
    host = sdk("execute", compiled, world, "cpu")
    device = host if target == "cpu" else sdk("execute", compiled, world, target)
    assert sha(compiled) == baseline
    assert device["backend"] == target and device["kernel"] == "local_step"
    assert device["program_sha256"] == host["program_sha256"]
    assert device["frames"] == host["frames"] and device["checked_writes"] == 96 * 48 * 2
    bits = device["frames"][1]["bits"]
    centers = "".join(bits[(m // 32 * 3 + 1) * 96 + m % 32 * 3 + 1] for m in range(512))
    assert centers == expected
    receipts.append(
        {k: v for k, v in device.items() if k != "frames"}
        | {"center_cases": 512, "output_sha256": hashlib.sha256(bits.encode()).hexdigest()}
    )
    return program


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    kit = tmp / "kit"
    sdk("new", "engine", kit)
    worker = cli.with_name("biosphere-life" + ("" if target == "cpu" else "-" + target))
    executable = sha(worker)
    source = kit / "local.yaml"
    compiled = tmp / "program.json"
    world = write(
        tmp / "world.json",
        {
            "schema": "binary-world.v1",
            "width": 96,
            "height": 48,
            "steps": 2,
            "boundary": "fixed_zero",
            "cells": [p for m in range(512) for p in positions(m)],
        },
    )
    receipts = []
    life = check_program(
        source,
        truth(
            lambda m: (m & ~16).bit_count() == 3 or (bool(m & 16) and (m & ~16).bit_count() == 2)
        ),
    )
    assert life["budget"]["instructions"] == 8
    l1 = json.loads((Path(__file__).resolve().parents[1] / "fixtures/expected.json").read_text())[
        "torus"
    ]
    result = sdk("execute", compiled, kit / "world.yaml", target)
    assert len(result["frames"]) == len(l1)
    for frame, cells in zip(result["frames"], l1, strict=True):
        assert [i for i, v in enumerate(frame["bits"]) if v == "1"] == sorted(
            y * 11 + x for x, y in cells
        )
    other = write(
        tmp / "other.yaml",
        "# same operation\n" + source.read_text().replace("version: 1", "version: 2"),
    )
    assert sdk("compile", other)["semantic_sha256"] == life["semantic_sha256"]
    prefix = source.read_text().split("emit:")[0]

    def edited(expr):
        return (
            prefix
            + "  se: {read: neighbors.alive, type: bool, index: 7}\nemit:\n  next.alive: "
            + json.dumps(expr)
            + "\nlimits: {instructions: 64, emits: 1}\n"
        )

    n = {"var": "n"}
    se = {"var": "se"}
    rule = {"select": [{"lt": [n, 4]}, se, {"not": [{"var": "alive"}]}]}
    prog = check_program(
        write(other, edited(rule)),
        truth(lambda m: bool(m & 256) if (m & ~16).bit_count() < 4 else not (m & 16)),
    )
    assert prog["semantic_sha256"] != life["semantic_sha256"]

    def signed(i):
        return {"i32": i}

    expr = {
        "all": [
            {"eq": [{"div": [{"sub": [signed(2), signed(9)]}, signed(2)]}, signed(-3)]},
            {"eq": [{"abs": [{"min": [signed(-8), signed(1)]}]}, signed(8)]},
            {"eq": [{"max": [{"mul": [signed(-3), signed(-2)]}, signed(-1)]}, signed(6)]},
            {"lt": [{"add": [signed(-2), signed(1)]}, signed(0)]},
            {"eq": [{"mul_mod": [4294967295, 4294967295]}, 1]},
            {"eq": [{"add_mod": [4294967295, 1]}, 0]},
            {"eq": [{"sub_mod": [0, 1]}, 4294967295]},
            {"eq": [{"div": [n, 2]}, 2]},
        ]
    }
    prog = check_program(
        write(other, edited(expr)), truth(lambda m: (m & ~16).bit_count() in (4, 5))
    )
    # Three bindings, 31 literals and 30 conjunctions fill every register.
    full = check_program(write(other, edited({"all": [True] * 31})), "1" * 512)
    assert full["budget"]["registers"] == 64
    prog = full
    before = sha(compiled)
    for bad, reason in [
        ({"var": "missing"}, "unbound variable"),
        (n, "must be bool"),
        ({"eq": [n, False]}, "type mismatch"),
        ({"lt": [1]}, "arity"),
        ({"div": [0, 0]}, "zero divisor"),
        ({"div": [1, n]}, "zero divisor"),
        ({"add": [signed(2147483647), signed(1)]}, "signed overflow"),
        ({"div": [signed(-2147483648), signed(-1)]}, "signed overflow"),
        ({"abs": [signed(-2147483648)]}, "signed overflow"),
        ({"add": [1, 2]}, "explicit modular"),
        ({"any": []}, "operand list"),
        ({"f32": 1.0}, "operand list"),
        ({"loop": [1]}, "unknown operator"),
        ({"select": [True, True, 1]}, "select"),
        ({"all": [True] * 33}, "budget exceeded"),
    ]:
        sdk("compile", write(other, edited(bad)), error=reason)
    for old, new, reason in [
        ("index: 7", "index: 8", "Moore index"),
        ("version: 1", "version: 1\nversion: 1", "duplicate key"),
        ("writes: [next.alive]", "writes: [self.alive]", "invalid local transition"),
        ("reads: [self.alive, neighbors.alive]", "reads: [self.alive]", "read set"),
        ("emits: 1", "emits: 2", "emits"),
        ("instructions: 64", "instructions: 65", "instruction limit"),
        ("id: life.local", "id: !run life.local", "explicit YAML tags"),
    ]:
        sdk("compile", write(other, edited(rule).replace(old, new)), error=reason)
    assert sha(compiled) == before and sha(worker) == executable
    for key, value in [
        ("instructions", [3, 99, 99, 0]),
        ("instructions", [99, 1, 0, 0]),
        ("types", "invalid"),
        ("paths", "/invalid"),
    ]:
        broken = copy.deepcopy(prog)
        broken[key][-1] = value
        sdk("execute", write(other, broken), world, target, error="invalid instruction")
    sdk(
        "execute",
        write(other, {**prog, "truth": "0" * 512}),
        world,
        target,
        error="changed program",
    )
    sdk("execute", compiled, write(other, {"schema": "bad"}), target, error="expected binary-world")
    assert (
        sdk("execute", compiled, world, target)["program_sha256"] == receipts[-1]["program_sha256"]
    )
    missing = "cuda" if target != "cuda" else "metal"
    if not cli.with_name("biosphere-life-" + missing).is_file():
        sdk("execute", compiled, world, missing, error="unavailable on required backend")
    # Subsequent physical providers must execute the same frozen programs and worlds.
    reference = Path(__file__).resolve().parents[2] / "benchmarks/receipts/rul02-cpu-arm64.json"
    for actual, expected in zip(receipts, json.loads(reference.read_bytes())["runs"], strict=True):
        for key in ("program_sha256", "semantic_sha256", "world_sha256", "output_sha256"):
            assert actual[key] == expected[key], (key, actual[key], expected[key])
    output.write_text(
        json.dumps(
            {
                "schema": "rul02-verification.v1",
                "worker_sha256": executable,
                "l1_frames": len(l1),
                "runs": receipts,
            },
            indent=2,
        )
        + "\n"
    )
