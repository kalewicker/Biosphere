"""Biosphere E11 independent Life queue. Local by default, no listening socket."""

import argparse
import json
import sqlite3
import subprocess
import sys
from functools import partial
from pathlib import Path

from .budget import BOUND
from .protocol import LIMIT, PROFILES, describe, parse, require
from .queue import initialize, transact
from .worker import contact, work


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="cmd", required=True)
    for op in ("init", "describe", "enroll", "work", "submit", "rpc", "report", "stop"):
        c = commands.add_parser(op)
        if op in ("init", "enroll", "rpc", "report", "stop"):
            c.add_argument("root", type=Path)
        if op == "init":
            c.add_argument("profile", choices=PROFILES)
            c.add_argument(
                "--policy",
                action="store_true",
                help="select a boundary and verify both reflections",
            )
            c.add_argument("--wall-seconds", type=int)
            for unit in BOUND:
                c.add_argument("--" + unit.replace("_", "-"), type=int)
            c.add_argument("--ttl", type=int, default=60)
        if op in ("work", "submit"):
            c.add_argument("destination")
        if op in ("work", "submit", "rpc", "enroll"):
            c.add_argument("name")
        if op in ("enroll", "submit"):
            c.add_argument("file", type=Path)
        if op in ("describe", "work"):
            c.add_argument("backend", choices=["cpu", "metal", "cuda", "rocm"])
            c.add_argument("--bin", type=Path, default=Path("build/cpu-dev"))
            c.add_argument("--memory-mib", type=int, default=64)
        if op == "work":
            c.add_argument("--spool", type=Path, required=True)
            c.add_argument("--hold", action="store_true")
    a = p.parse_args()
    try:
        if a.cmd == "init":
            limits = {k: getattr(a, k) for k in BOUND if getattr(a, k) is not None}
            result = initialize(
                a.root,
                a.profile,
                a.ttl,
                policy=a.policy,
                limits=limits,
                wall_seconds=a.wall_seconds,
            )
        elif a.cmd == "stop":
            transact(a.root, msg={"op": "stop"}, admin=True)
            result = transact(a.root)
        elif a.cmd == "describe":
            result = describe(a.bin, a.backend, a.memory_mib)
        elif a.cmd == "enroll":
            result = transact(
                a.root,
                a.name,
                {"op": "enroll", "descriptor": parse(a.file.read_bytes())},
                admin=True,
            )
        elif a.cmd == "rpc":
            message = parse(sys.stdin.buffer.read(LIMIT + 1))
            require(message["op"] in ("pull", "heartbeat", "finish"), "invalid worker request")
            result = transact(a.root, a.name, message)
        elif a.cmd == "report":
            result = transact(a.root)
        elif a.cmd == "submit":
            message = parse(a.file.read_bytes())
            require(message["op"] == "finish", "expected completed attempt")
            result = contact(a.destination, a.name, message)
        else:
            result = work(
                a.bin,
                a.backend,
                a.memory_mib,
                a.name,
                a.spool,
                partial(contact, a.destination, a.name),
                a.hold,
            )
    except (
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        p.error(str(exc))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
