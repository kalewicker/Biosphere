"""Persistent projection worker. Each exchange covers one complete Jacobi group."""

import json
import math
import select
import subprocess
from collections import Counter
from contextlib import contextmanager

from runtime.plan import encode, integer, require, unique

from .solver import distance


def buffer_bytes(n, m):
    return 4 * (12 * m + 5 * n + 1)


class Projection:
    def __init__(self, process, backend):
        self.process = process
        self.info = self.receive()
        require(
            self.info["backend"] == backend
            and self.info["operation"] == "mesh.jacobi32.v1"
            and self.info["device"]
            and self.info["runtime"]
            and integer(self.info["group_width"]),
            "Invalid mesh provider",
        )
        self.dispatches = self.peak = 0

    def receive(self):
        require(select.select([self.process.stdout], [], [], 30)[0], "Mesh worker timeout")
        line = self.process.stdout.readline(1024 * 1024)
        require(line.endswith(b"\n"), "Missing or oversized mesh response")
        return json.loads(line, object_pairs_hook=unique)

    def placement(self):
        return {**self.info, "dispatches": self.dispatches, "device_buffer_bytes": self.peak}

    def project(self, mesh, p, constraints):
        rows = []
        degree = Counter()
        skipped = 0
        for a, b, rest in constraints:
            wa, wb = mesh.inverse_mass[a], mesh.inverse_mass[b]
            length = distance(p, a, b)
            require(length > mesh.min_length, "Undefined mesh normal")
            rows.append([a, b, p[b][0] - p[a][0], p[b][1] - p[a][1], length, length - rest, wa, wb])
            if wa:
                degree[a] += 1
            if wb:
                degree[b] += 1
            if not wa and not wb:
                skipped += 1
        self.process.stdin.write((encode([len(p), rows]) + "\n").encode())
        self.process.stdin.flush()
        response = self.receive()
        divisor = max(degree.values(), default=1)
        size = buffer_bytes(len(p), len(rows))
        self.dispatches += 2
        self.peak = max(self.peak, size)
        require(
            response["dispatches"] == self.dispatches
            and response["device_buffer_bytes"] == size
            and response["fixed_pairs"] == skipped
            and response["divisor"] == divisor,
            "Invalid mesh reduction receipt",
        )
        result = list(p)
        for i, (dx, dy) in enumerate(response["shifts"]):
            require(math.isfinite(dx) and math.isfinite(dy), "Nonfinite mesh correction")
            if degree[i]:
                result[i] = [p[i][0] + dx, p[i][1] + dy]
            else:
                require(dx == dy == 0, "Moved an inactive vertex")
        require(len(response["shifts"]) == len(p), "Missing mesh corrections")
        return result, divisor, skipped


@contextmanager
def session(worker, backend):
    with subprocess.Popen([worker], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            yield Projection(process, backend)
            process.stdin.close()
            require(process.wait(timeout=10) == 0, "Mesh worker failed")
        finally:
            if process.poll() is None:
                process.kill()


def execute(mesh, prior, binary, backend):
    require(
        binary is not None and backend in ("metal", "cuda", "rocm"),
        "Expected an installed mesh backend",
    )
    with session(binary / f"biosphere-mesh-{backend}", backend) as provider:
        return mesh.run(prior, provider)
