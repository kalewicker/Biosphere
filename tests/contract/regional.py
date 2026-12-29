"""RUL05. Independently check winning laws, synchronous states and absolute clock replay."""

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, error=None):
    p = subprocess.run([cli, *map(str, args)], capture_output=True, check=False, timeout=45)
    if error:
        assert p.returncode in (1, 2) and error in p.stderr.decode() and not p.stdout, (
            args,
            p.returncode,
            p.stderr,
            p.stdout[:200],
        )
    else:
        assert p.returncode == 0, (args, p.stderr)
        return json.loads(p.stdout)


def write(name, obj):
    path = tmp / name
    path.write_text(json.dumps(obj))
    return path


def compile_rule(spec, error=None):
    return call("sdk", "compile", write("draft.json", spec), error=error)


def execute(rule, world, previous=None, device="cpu", error=None):
    args = [write("prior.json", previous)] if previous else []
    return call("sdk", "execute", write("program.json", rule), world, device, *args, error=error)


def increments():
    compiled = call("sdk", "compile", examples / "regional-increments.yaml")
    world = examples / "increment-world.yaml"
    result = execute(compiled, world)
    assert result["keys"] == ["baseline", "boost", "brake"]
    expected = [0] * 7
    for t, frame in enumerate(result["frames"][1:]):
        owners = "0000000" if t < 4 or t >= 8 else "0011100" if t < 6 else "0012200"
        expected = [v + [1, 3, -2][int(k)] for v, k in zip(expected, owners, strict=True)]
        assert frame == {"tick": t + 1, "owners": owners, "values": expected}
    assert expected == [9, 9, 17, 7, 7, 9, 9]
    request = {"schema": "increment-world.v1", "values": [0] * 7}
    for t in (4, 5, 6, 7, 8):
        prior = execute(compiled, write("prefix.json", dict(request, steps=t)))
        continuation = write("rest.json", {"schema": "increment-world.v1", "steps": 9 - t})
        suffix = execute(compiled, continuation, prior)
        assert suffix["frames"][1:] == result["frames"][t + 1 :]
        assert suffix["checkpoint"] == result["checkpoint"]
    prior["checkpoint"]["state"]["tick"] -= 1
    execute(compiled, continuation, prior, error="invalid regional checkpoint")
    doc = compiled["plan"]
    permuted = copy.deepcopy(doc)
    permuted["overrides"].reverse()
    permuted["overrides"][0]["cells"].reverse()
    other = compile_rule(permuted)
    assert other["semantic_sha256"] == compiled["semantic_sha256"]
    assert execute(other, world)["frames"] == result["frames"]
    # Equal ranks may touch at spatial or temporal endpoints, never inside both intervals.
    first = {"rect": [0, 0, 3, 1], "ticks": [0, 2], "precedence": 1, "rule": "brake"}
    adjacent = dict(first, rect=[3, 0, 7, 1], rule="boost")
    later = dict(first, ticks=[2, 3], rule="boost")
    legal = compile_rule(dict(doc, overrides=[first, adjacent, later]))
    frames = execute(legal, world)["frames"]
    assert [f["owners"] for f in frames[1:4]] == ["2221111", "2221111", "1110000"]
    for change, reason in [
        (dict(first, rect=[2, 0, 7, 1]), "ambiguous regional precedence"),
        (
            {"cells": [[2, 0]], "ticks": [1, 3], "precedence": 1, "rule": "boost"},
            "ambiguous regional precedence",
        ),
        (dict(first, rect=[3, 0, 3, 1]), "empty rectangle"),
        (dict(first, ticks=[3, 3]), "empty tick interval"),
        (dict(first, rect=[0, 0, 8, 1]), "invalid x"),
        (dict(first, rule="absent"), "unknown regional rule"),
        (dict(first, precedence=-1), "invalid precedence"),
        (
            {"cells": [[1, 0], [1, 0]], "ticks": [4, 5], "precedence": 2, "rule": "boost"},
            "duplicate mask",
        ),
        ({"rect": [0, 0, 2, 1], "ticks": [0, 1], "rule": "brake"}, "explicit precedence"),
    ]:
        compile_rule(dict(doc, overrides=[first, change]), error=reason)
    for x, program in [(2**31 - 1, compiled), (-(2**31), legal)]:
        execute(
            program,
            write("overflow.json", dict(request, values=[x] * 7, steps=1)),
            error="signed overflow",
        )
    execute(compiled, world, device="metal", error="require cpu")
    call(
        "project",
        "laws",
        "start",
        examples / "regional-increments.yaml",
        world,
        tmp / "bad.json",
        error="Expected binary regional rules",
    )


def oracle(world, stop=48):
    w, h = 11, 9
    live = {tuple(xy) for xy in world["cells"]}
    coords = [(x, y) for y in range(h) for x in range(w)]

    def bits():
        return "".join("1" if c in live else "0" for c in coords)

    frames = [{"tick": 0, "bits": bits()}]
    for t in range(world["steps"]):
        out = set()
        owners = ""
        for x, y in coords:
            if 8 <= t < 10 and t < stop and (x, y) in {(3, 3), (5, 4)}:
                owners += "1"
                value = (x, y) not in live
            elif 4 <= t < 12 and t < stop and 2 <= x < 6 and 1 <= y < 5:
                owners += "0"
                value = (x, y) in live
            else:
                owners += "2"
                neighbors = {(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j}
                if world["boundary"] == "periodic":
                    neighbors = {(a % w, b % h) for a, b in neighbors}
                count = len(live & neighbors)
                value = count == 3 or (count == 2 and (x, y) in live)
            if value:
                out.add((x, y))
        live = out
        frames.append({"tick": t + 1, "bits": bits(), "owners": owners})
    return frames


def binary():
    source = examples / "regional-life.yaml"
    prog = call("sdk", "compile", source)
    world = call("draft-source", templates / "world.yaml")["document"]
    world["steps"] = 16
    world["cells"] += [[10, 8], [10, 0], [10, 1]]
    for boundary in ["fixed_zero", "periodic"]:
        world["boundary"] = boundary
        path = write("world.json", world)
        result = execute(prog, path, device=backend)
        assert result["kernel"] == "regional_step" and result["backend"] == backend
        assert result["checked_writes"] == 16 * 99 and result["keys"] == [
            "freeze",
            "invert",
            "life",
        ]
        assert result["frames"] == oracle(world)
        assert execute(prog, path)["frames"] == result["frames"]
    damaged = copy.deepcopy(prog)
    damaged["plan"]["overrides"][0]["precedence"] = 8
    execute(damaged, path, device=backend, error="changed regional program")
    execute(
        prog,
        write("size.json", dict(world, width=12)),
        device=backend,
        error="regional grid mismatch",
    )
    # Ensure no owner is silently truncated to fewer than four bits.
    source_doc = call("draft-source", source)["document"]
    many = dict(
        source_doc,
        rules={f"key{i:02}": source_doc["rules"]["freeze"] for i in range(16)},
        default="key15",
        overrides=[],
    )
    full = execute(compile_rule(many), path, device=backend)
    assert all(
        f["owners"] == "f" * 99 and f["bits"] == full["frames"][0]["bits"]
        for f in full["frames"][1:]
    )

    def laws(*args, device=backend, error=None):
        return call("project", "laws", *args, "--backend", device, error=error)

    parent, edited, restored, continued = [
        tmp / name for name in ("base", "patch", "restore", "continue")
    ]
    laws("start", templates / "local.yaml", path, parent)
    laws("fork", parent, 4, edited, "--rule", source)
    row = json.loads(edited.read_bytes())["branches"][-1]
    assert row["owners"] == [f["owners"] for f in result["frames"][5:]]
    assert row["bits"] == [f["bits"] for f in result["frames"][4:]]
    assert row["device"]["kernel"] == "regional_step"
    laws("fork", edited, 8, continued)
    tail = json.loads(continued.read_bytes())["branches"][-1]
    assert tail["owners"] == row["owners"][4:] and tail["bits"] == row["bits"][4:]
    laws("fork", edited, 9, restored, "--restore", 1)
    end = json.loads(restored.read_bytes())["branches"][-1]
    assert end["bits"] == [f["bits"] for f in oracle(world, 9)[9:]]
    for tick in (3, 4, 7, 8, 9, 11, 12):
        replay = laws("replay", restored, "--from-tick", tick, device="cpu")
        assert replay["verified"] and replay["transitions"][0]["from"] == tick
    assert laws("replay", continued, "--from-tick", 8)["verified"]
    # Rehash a change of ownership without touching a single grid bit.
    invalid = json.loads(edited.read_bytes())
    bad = invalid["branches"][-1]
    bad["owners"][0] = "2" * 99
    del bad["head"]
    bad["head"] = hashlib.sha256(
        json.dumps(bad, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    laws("replay", write("bad-owner.json", invalid), device="cpu", error="Replay diverged")
    source_doc["rules"]["freeze"]["limits"]["instructions"] = 33
    laws(
        "fork",
        parent,
        4,
        tmp / "unauthorized",
        "--rule",
        write("large.json", source_doc),
        error="exceeds original authority",
    )


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    supplied = Path(sys.argv[1]).resolve()
    backend = sys.argv[2]
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", supplied.parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    templates = prefix / "share/biosphere/sdk-templates"
    if backend == "cpu":
        increments()
    binary()
