"""Immutable, replay-checked histories of experimenter edits to local lattice laws."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from .plan import MIB, digest, encode, integer, read, require, unique

SCHEMA = "biosphere.local-history.v1"
TARGETS = ("cpu", "metal", "cuda", "rocm")
MAX_BRANCHES = 16
MAX_BYTES = 24 * MIB


def kernel(program):
    require(isinstance(program, dict), "Expected a local lattice expression")
    if program.get("schema") == "regional-program.v1":
        require(
            isinstance(program.get("plan"), dict) and program["plan"].get("profile") == "binary",
            "Expected binary regional rules",
        )
        return "regional_step"
    require(program.get("schema") == "local-program.v1", "Expected a local lattice expression")
    return "local_step"


def publish(path, history):
    """Install a complete archive without replacing an existing history."""
    raw = encode(history).encode()
    require(len(raw) <= MAX_BYTES, "History exceeds 24 MiB")
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / "history"
        with staged.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(staged, path)


def load(path, expect=None):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_BYTES,
        "Invalid history file",
    )
    try:
        result = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("Invalid history nesting") from exc
    require(
        isinstance(result, dict)
        and result.keys() == {"schema", "branches"}
        and result["schema"] == SCHEMA,
        "Invalid history schema",
    )
    branches = result["branches"]
    require(
        isinstance(branches, list) and 1 <= len(branches) <= MAX_BRANCHES, "Invalid branch count"
    )
    for row in branches:
        require(
            isinstance(row, dict)
            and row["head"] == digest({k: v for k, v in row.items() if k != "head"}),
            "History checksum mismatch",
        )
        device = row["device"]
        require(
            isinstance(device, dict)
            and device.keys() == {"backend", "device", "architecture", "runtime", "kernel"}
            and all(isinstance(v, str) for v in device.values())
            and device["backend"] in TARGETS
            and device["kernel"] == kernel(row.get("program")),
            "Invalid execution receipt",
        )
    require(expect is None or branches[-1]["head"] == expect, "Unexpected history head")
    return result


def active(history, tick):
    return next(b for b in reversed(history["branches"]) if b["tick"] <= tick)


def snapshot(history, tick):
    root = history["branches"][0]
    integer(tick, 0, root["stop"])
    row = active(history, tick)
    bits = row["bits"][tick - row["tick"]]
    return {
        "tick": tick,
        "bits": bits,
        "grid": root["grid"],
        "instruction_limit": root["instruction_limit"],
        "program_sha256": row["program_sha256"],
        "version": row["program"]["version"],
        "branch": row["head"],
    }


def dense(state, steps, program):
    return encode(
        {
            "schema": "binary-grid.v1",
            **state["grid"],
            "instruction_limit": state["instruction_limit"],
            "steps": steps,
            **({"start_tick": state["tick"]} if kernel(program) == "regional_step" else {}),
            "bits": state["bits"],
        }
    )


def summary(history):
    branches = history["branches"]
    return {
        "head": branches[-1]["head"],
        "stop": branches[0]["stop"],
        "grid": branches[0]["grid"],
        "branches": [
            {
                k: b[k]
                for k in (
                    "head",
                    "parent",
                    "tick",
                    "action",
                    "program_sha256",
                    "checkpoint_sha256",
                    "device",
                )
            }
            | {"version": b["program"]["version"]}
            for b in branches
        ],
    }


class Laws:
    def __init__(self, binary, backend="cpu"):
        require(backend in TARGETS, "Unsupported law backend")
        self.cli = binary / "biosphere"
        self.backend = backend

    def sdk(self, *args):
        p = subprocess.run([self.cli, "sdk", *args], capture_output=True, check=False, timeout=60)
        require(p.returncode == 0, p.stderr.decode(errors="replace")[:1024])
        return json.loads(p.stdout)

    def compile(self, source):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "rule.yaml"
            path.write_text(source)
            program = self.sdk("compile", path)
            kernel(program)
            return program

    def run(self, program, world):
        with tempfile.TemporaryDirectory() as d:
            p, w = Path(d) / "program.json", Path(d) / "world.yaml"
            p.write_text(encode(program))
            w.write_text(world)
            result = self.sdk("execute", p, w, self.backend)
        require(
            result["backend"] == self.backend and result["kernel"] == kernel(program),
            "Wrong law worker",
        )
        return result

    def start(self, source, world):
        program = self.compile(source)
        return self.append({"schema": SCHEMA, "branches": []}, 0, "start", program, world)

    def fork(self, history, tick, source=None, restore=None):
        require(source is None or restore is None, "Choose one operation")
        if source is not None:
            return self.append(history, tick, "patch", self.compile(source))
        if restore is not None:
            program = next(
                (b["program"] for b in history["branches"] if b["program"]["version"] == restore),
                None,
            )
            require(program is not None, "Unknown historical version")
            return self.append(history, tick, "restore", program)
        return self.append(history, tick, "continue", history["branches"][-1]["program"])

    def append(self, history, tick, action, program, world=None):
        regional = kernel(program) == "regional_step"
        branches = history["branches"]
        require(len(branches) < MAX_BRANCHES, "Branch budget exhausted")
        row = {
            "tick": tick,
            "action": action,
            "program": program,
            "origin": "experimenter",
            "parent": None,
            "checkpoint_sha256": None,
        }
        if not branches:
            require(
                action == "start" and type(tick) is int and tick == 0 and isinstance(world, str),
                "Invalid initial law",
            )
            row["world"] = world
        else:
            root, parent = branches[0], branches[-1]
            integer(tick, parent["tick"] + int(len(branches) > 1), root["stop"] - 1)
            state = snapshot(history, tick)
            row.update(parent=parent["head"], checkpoint_sha256=digest(state))
            require(program["id"] == root["program"]["id"], "Changing the law ID is forbidden")
            if action == "patch":
                require(
                    program["version"] > max(b["program"]["version"] for b in branches),
                    "Increase the rule version",
                )
            elif action == "restore":
                require(
                    any(encode(program) == encode(b["program"]) for b in branches[:-1]),
                    "Unknown historical version",
                )
                require(program != parent["program"], "Version already active")
            else:
                require(
                    action == "continue" and program == parent["program"], "Invalid continuation"
                )
            world = dense(state, root["stop"] - tick, program)
        result = self.run(program, world)
        if regional:
            require(result["start_tick"] == tick, "Regional clock mismatch")
            row["owners"] = [f["owners"] for f in result["frames"][1:]]
        row.update(
            grid={k: result[k] for k in ("width", "height", "boundary")},
            stop=tick + result["steps"],
            instruction_limit=result["instruction_limit"],
            device={
                k: result[k] for k in ("backend", "device", "architecture", "runtime", "kernel")
            },
            program_sha256=result["program_sha256"],
            world_sha256=result["world_sha256"],
            bits=[f["bits"] for f in result["frames"]],
        )
        if branches:
            require(
                row["instruction_limit"] <= root["instruction_limit"],
                "Instruction limit exceeds original authority",
            )
            require(row["bits"][0] == state["bits"], "Patch changed the committed boundary")
            if action == "continue":
                require(
                    row["bits"] == parent["bits"][tick - parent["tick"] :]
                    and (
                        not regional or row["owners"] == parent["owners"][tick - parent["tick"] :]
                    ),
                    "Unchanged continuation diverged",
                )
        row["head"] = digest(row)
        return {"schema": SCHEMA, "branches": [*branches, row]}

    def verify(self, history):
        """Reconstruct each independent continuation. Use recorded hardware only as provenance."""
        checked = {"schema": SCHEMA, "branches": []}
        for row in history["branches"]:
            checked = self.append(
                checked, row["tick"], row["action"], row["program"], row.get("world")
            )
            actual = checked["branches"][-1]
            actual["device"] = row["device"]
            actual["head"] = digest({k: v for k, v in actual.items() if k != "head"})
            require(encode(actual) == encode(row), "Replay diverged from recorded history")
        return checked

    def replay(self, history, tick):
        """Resume the selected lineage at tick, consuming only strictly future events."""
        stop = history["branches"][0]["stop"]
        integer(tick, 0, stop - 1)
        state = snapshot(history, tick)
        future = [b for b in history["branches"] if b["tick"] > tick]
        program = active(history, tick)["program"]
        transitions = []
        for event in [*future, None]:
            end = event["tick"] if event else stop
            result = self.run(program, dense(state, end - tick, program))
            if kernel(program) == "regional_step":
                row = active(history, tick)
                start = tick - row["tick"]
                require(
                    result["start_tick"] == tick
                    and [f["owners"] for f in result["frames"][1:]]
                    == row["owners"][start : start + end - tick],
                    "Restored regional ownership diverged",
                )
            for frame in result["frames"]:
                require(
                    frame["bits"] == snapshot(history, tick + frame["tick"])["bits"],
                    "Restored trajectory diverged",
                )
            transitions.append(
                {
                    "from": tick,
                    "until": end,
                    "version": program["version"],
                    "program_sha256": result["program_sha256"],
                }
            )
            if event:
                tick = end
                state = snapshot(history, tick)
                program = event["program"]
        return {
            "verified": True,
            "backend": self.backend,
            "transitions": transitions,
            **summary(history),
        }


def arguments(sub):
    parser = sub.add_parser("laws", help="fork and replay local expression histories")
    commands = parser.add_subparsers(dest="operation", required=True)
    for name in ("start", "fork", "replay"):
        cmd = commands.add_parser(name)
        if name == "start":
            cmd.add_argument("source", type=Path)
            cmd.add_argument("world", type=Path)
        else:
            cmd.add_argument("history", type=Path)
            cmd.add_argument("--expect", help="required input history digest")
            cmd.add_argument("--branch", type=int, help="zero-based recorded branch")
        if name == "fork":
            cmd.add_argument("tick", type=int)
            op = cmd.add_mutually_exclusive_group()
            op.add_argument("--rule", type=Path)
            op.add_argument("--restore", type=int, metavar="VERSION")
        if name == "replay":
            cmd.add_argument("--from-tick", type=int, default=0)
        else:
            cmd.add_argument("output", type=Path)
        cmd.add_argument("--backend", choices=TARGETS, default="cpu")


def execute(args):
    engine = Laws(args.bin, args.backend)
    if args.operation == "start":
        history = engine.start(read(args.source), read(args.world))
    else:
        history = engine.verify(load(args.history, args.expect))
        if args.branch is not None:
            end = integer(args.branch, 0, len(history["branches"]) - 1)
            history["branches"] = history["branches"][: end + 1]
        if args.operation == "replay":
            return engine.replay(history, args.from_tick)
        history = engine.fork(
            history, args.tick, read(args.rule) if args.rule else None, args.restore
        )
    publish(args.output, history)
    return summary(history)
