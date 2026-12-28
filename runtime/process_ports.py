"""Level 6 process participants. Only the enclosing environment can publish state."""

import json
import socket
import subprocess
import time
from pathlib import Path

from .exchange import validate_ports
from .plan import MIB, digest, encode, file_id, integer, name, require, unique


def descriptor(path, data):
    require(
        set(data)
        == {"api", "id", "version", "state_schema", "ports", "worker", "host_mib", "state_bytes"},
        "invalid process port manifest",
    )
    for key in ("id", "version", "state_schema"):
        name(data[key])
    validate_ports(data["ports"])
    integer(data["host_mib"], 16, 4096)
    integer(data["state_bytes"], 1, 65536)
    worker = (path.parent / data["worker"]).resolve(strict=True)
    require(worker.is_file() and worker.stat().st_size <= MIB, "invalid port worker")
    spec = {k: v for k, v in data.items() if k != "worker"}
    spec.update(
        kind="process",
        backend="cpu",
        operation="exchange.v1",
        level=6,
        capabilities=["checkpoint", "ports"],
        sha256=file_id(worker),
    )
    return spec, spec, worker


def receive(sock):
    deadline = time.monotonic() + 2

    def take(n):
        data = bytearray()
        while len(data) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            sock.settimeout(left)
            part = sock.recv(n - len(data))
            require(part, "external port disconnected")
            data.extend(part)
        return data

    size = int.from_bytes(take(4), "big")
    require(0 < size <= 4096, "invalid external frame size")
    return json.loads(take(size), object_pairs_hook=unique)


def send(sock, frame):
    data = encode(frame).encode()
    require(len(data) <= 4096, "external frame too large")
    sock.settimeout(2)
    sock.sendall(len(data).to_bytes(4, "big") + data)


class ProcessNode:
    child = None

    def __init__(self, payload, key, stack):
        self.key = key
        plugin = payload["plugin"]
        req = payload["request"]
        role = "process/" + key
        spec = plugin["providers"][role]
        self.limit = spec["state_bytes"]
        self.period = plugin["periods"][key]
        self.tick = req.get("first", 0)
        self.folder = Path("process-" + key).resolve()
        self.folder.mkdir()
        worker = self.folder / "worker"
        with Path(payload["paths"][role]).open("rb") as source:
            worker.write_bytes(source.read(MIB + 1))
        require(file_id(worker) == spec["sha256"], "changed process provider")
        worker.chmod(0o700)
        run = req.get("run_id", digest(plugin))
        attempt = req.get("attempt_id", "preflight")
        self.base = {"protocol": 1, "level": 6, "run_id": run, "attempt_id": attempt, "node": key}
        job = dict(
            self.base,
            period=self.period,
            stop=plugin["stop"],
            first=self.tick,
            restoring="state" in req,
            config=req["config"][key],
            ports=spec["ports"],
        )
        (self.folder / "job.json").write_text(encode(job))
        self.seq = 0
        self.sock, peer = socket.socketpair()
        stack.enter_context(self.sock)
        with peer:
            proc = subprocess.Popen(
                [worker, "job.json", ".", str(peer.fileno())],
                cwd=self.folder,
                pass_fds=(peer.fileno(),),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )
        stack.callback(self.close, proc)
        self.proc = proc
        hello = dict(self.base, kind="hello", seq=0, request_id=digest(job), payload_ref="job.json")
        send(self.sock, hello)
        require(
            encode(receive(self.sock)) == encode(dict(hello, kind="ready")),
            "invalid Level 6 handshake",
        )

    def close(self, proc):
        self.sock.close()
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    def finish(self):
        self.sock.shutdown(socket.SHUT_WR)
        self.sock.settimeout(2)
        require(
            not self.sock.recv(1) and self.proc.wait(timeout=2) == 0,
            "unexpected external data or process failure",
        )

    def request(self, kind, **payload):
        self.seq += 1
        path = self.folder / "input.json"
        data = encode(payload)
        require(len(data) <= 131072, "oversized process input")
        path.write_text(data)
        output = self.folder / "candidate.json"
        output.unlink(missing_ok=True)
        frame = dict(
            self.base,
            kind=kind,
            seq=self.seq,
            tick=self.tick,
            clock=self.tick // self.period,
            payload_ref=path.name,
            sha256=digest(payload),
        )
        frame["request_id"] = digest(frame)
        send(self.sock, frame)
        try:
            reply = receive(self.sock)
        except TimeoutError:
            # A missed boundary invalidates the interval, even if a late proposal arrives.
            try:
                send(self.sock, dict(frame, kind="status"))
                receive(self.sock)
            except (OSError, ValueError):
                pass
            raise ValueError(f"{self.key} missed {kind} barrier at tick {self.tick}") from None
        require(
            isinstance(reply, dict)
            and encode(reply)
            == encode(
                dict(frame, kind="prepared", payload_ref=output.name, sha256=reply.get("sha256"))
            ),
            "invalid external barrier reply",
        )
        require(output.is_file() and not output.is_symlink(), "missing external candidate")
        with output.open("rb") as stream:
            raw = stream.read(self.limit + 1)
        require(len(raw) <= self.limit, "oversized external candidate")
        world = json.loads(raw, object_pairs_hook=unique)
        require(
            digest(world) == reply["sha256"]
            and isinstance(world, dict)
            and set(world) == {"state", "ports"}
            and isinstance(world["ports"], dict)
            and len(encode(world)) <= self.limit,
            "invalid external candidate",
        )
        return world

    def initial(self):
        return self.request("initial")

    def restore(self, world):
        require(
            digest(self.request("restore", state=world["state"])) == digest(world),
            "external restore mismatch",
        )

    def expose(self, world):
        return {self.key + "/" + name(k): v for k, v in world["ports"].items()}

    def apply(self, world, signals, changes):
        self.tick += 1

        def local(items):
            return {k.split("/")[1]: v for k, v in items.items() if k.startswith(self.key + "/")}

        return self.request(
            "settle",
            state=world["state"],
            signals=local(signals),
            changes={k: str(v) for k, v in local(changes).items()},
        )

    def advance(self, world, tick, due):
        require(
            tick == self.tick // self.period and due == (self.tick % self.period == 0),
            "external clock mismatch",
        )
        return self.request("advance", state=world["state"]) if due else world
