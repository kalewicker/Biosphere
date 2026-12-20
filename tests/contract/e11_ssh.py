"""Optional loopback transport check with a temporary SSH identity and a single fixed RPC."""

import asyncio
import json
import os
import shlex
import subprocess
import sys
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
    call("init", queue, "cpu")
    desc = tmp / "cpu.json"
    desc.write_text(json.dumps(call("describe", "cpu", "--bin", directory)))
    call("enroll", queue, "local", desc)

    async def rpc(stream):
        data = await stream.stdin.read(65537)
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
        for _ in range(2):
            result = await asyncio.to_thread(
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
            assert result["status"] == "accepted"
        assert call("report", queue)["accepted"] == 2
        print("OpenSSH loopback passed both Life trials")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        asyncio.run(check(Path(sys.argv[1]).resolve(), Path(temp)))
