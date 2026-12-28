"""Optional loopback transport check with a temporary SSH identity and a single fixed RPC."""

import asyncio
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import asyncssh

ROOT = Path(__file__).resolve().parents[2]


def call(*args, env=None):
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "distributed", *map(str, args)], cwd=ROOT, env=env, timeout=45
        )
    )


async def check(directory, tmp):
    queue = tmp / "queue"
    call("init", queue, "cpu", "--ttl", 4)
    desc = tmp / "cpu.json"
    desc.write_text(json.dumps(call("describe", "cpu", "--bin", directory)))
    call("enroll", queue, "local", desc)

    dropped = None

    async def rpc(stream):
        nonlocal dropped
        data = await stream.stdin.read(65537)
        message = json.loads(data)
        if message["op"] == "finish" and dropped is None:
            # Drop the first delivery before the coordinator sees it.
            dropped = message
            stream.channel.get_connection().abort()
            return
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "distributed",
            "rpc",
            str(queue),
            "local",
            cwd=ROOT,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        out, _ = await proc.communicate(data)
        stream.stdout.write(out)
        stream.exit(proc.returncode)

    host = asyncssh.generate_private_key("ssh-ed25519")
    identity = asyncssh.generate_private_key("ssh-ed25519")
    (tmp / "identity").write_bytes(identity.export_private_key())
    (tmp / "identity").chmod(0o600)
    (tmp / "authorized").write_bytes(identity.export_public_key())
    async with asyncssh.listen(
        "127.0.0.1",
        0,
        server_host_keys=[host],
        encoding=None,
        authorized_client_keys=str(tmp / "authorized"),
        process_factory=rpc,
    ) as server:
        port = server.get_port()
        (tmp / "known").write_bytes(f"[127.0.0.1]:{port} ".encode() + host.export_public_key())
        (tmp / "client").write_text(f"""Host e11-test
  HostName 127.0.0.1
  Port {port}
  IdentityFile "{tmp}/identity"
  IdentityAgent none
  IdentitiesOnly yes
  UserKnownHostsFile "{tmp}/known"
""")
        shim = tmp / "ssh"
        shim.write_text(
            f'#!/bin/sh\nexec /usr/bin/ssh -F {shlex.quote(str(tmp / "client"))} "$@"\n'
        )
        shim.chmod(0o700)
        env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ["PATH"])

        async def work():
            return await asyncio.to_thread(
                call,
                "work",
                "ssh:e11-test",
                "local",
                "cpu",
                "--bin",
                directory,
                "--spool",
                tmp / "spool",
                env=env,
            )

        try:
            await work()
        except subprocess.CalledProcessError as exc:
            assert exc.returncode == 2 and dropped is not None
        else:
            raise AssertionError("expected a lost SSH result")
        old = tmp / "spool" / (dropped["attempt"] + ".json")
        assert json.loads(old.read_bytes()) == dropped
        prior = call("report", queue)
        assert prior["unreconciled"] == [dropped["attempt"]] and prior["accepted"] == 0
        await asyncio.sleep(
            max(0, (prior["attempts"][0]["deadline"] - time.time_ns() // 1_000_000) / 1000) + 0.05
        )
        next_delivery = await work()
        assert next_delivery["status"] == "accepted"
        replacement = json.loads(Path(next_delivery["receipt"]).read_bytes())
        assert replacement["attempt"] != dropped["attempt"]
        for disposition in ("late", "duplicate"):
            assert (
                await asyncio.to_thread(call, "submit", "ssh:e11-test", "local", old, env=env)
                == disposition
            )
            report = call("report", queue)
            assert report["trials"][0]["accepted"] == replacement["attempt"]
            assert report["accepted"] == 1 and not report["unreconciled"]
            assert report["reported_steps"] == 96
            assert report["reported_ms"] == dropped["elapsed_ms"] + replacement["elapsed_ms"]
            assert [a["state"] for a in report["attempts"]] == ["late", "accepted"]
        assert (await work())["status"] == "accepted"
        final = call("report", queue)
        assert final["accepted"] == 2 and final["complete"] and final["recovery_exercised"]
        assert final["reported_steps"] == 144 and final["duplicates"] == 1
        print("OpenSSH loopback passed lost delivery, replacement, late charge and duplicate")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        asyncio.run(check(Path(sys.argv[1]).resolve(), Path(temp)))
