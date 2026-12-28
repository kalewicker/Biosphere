"""Immutable, digest-checked spatial frames for local Studio readers."""

import hashlib
import math
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from .plan import require

EXTENSIONS = {"life": "life", "field": "field", "hypergraph": "hg"}
MAX_BYTES = 16 * 1024 * 1024 + 36


@dataclass(frozen=True)
class Frame:
    profile: str
    tick: int
    raw: bytes
    width: int = 0
    height: int = 0
    periodic: bool = False
    edges: tuple = ()
    population: int = 0

    def pick(self, x, y):
        """Return the canonical cell and unmodified channels at world coordinates."""
        x, y = math.floor(x), math.floor(y)
        if self.periodic:
            x, y = x % self.width, y % self.height
        if not (0 <= x < self.width and 0 <= y < self.height):
            return None
        index = y * self.width + x
        if self.profile == "life":
            return x, y, (self.raw[28 + index],)
        return x, y, struct.unpack_from("<ff", self.raw, 36 + 8 * index)

    def tile(self, x, y, w, h, channel):
        require(0 <= x < x + w <= self.width and 0 <= y < y + h <= self.height, "Outside raster")
        data = bytearray()
        for row in range(y, y + h):
            i = row * self.width + x
            if self.profile == "life":
                data.extend(self.raw[28 + i : 28 + i + w])
            else:
                colors = struct.iter_unpack(
                    "<ff", memoryview(self.raw)[36 + 8 * i : 36 + 8 * (i + w)]
                )
                data.extend(round(min(1, max(0, pair[channel])) * 255) for pair in colors)
        return bytes(data)


def decode(profile, raw, tick, seed):
    require(28 <= len(raw) <= MAX_BYTES, "Invalid frame size")
    if profile == "hypergraph":
        magic, rule, at, _, _, n = struct.unpack_from("<8s5I", raw)
        require(
            magic == b"BSHGRF01" and rule <= 1 and at == tick and len(raw) == 28 + 16 * n,
            "Invalid graph frame",
        )
        # A seed-specific permutation of sorted edge slots avoids materializing the population.
        start = int.from_bytes(hashlib.sha256(str(seed).encode()).digest()[:8], "little") % max(
            1, n
        )
        stride = max(1, n // 12)
        while math.gcd(stride, n) != 1:
            stride += 1
        edges = tuple(
            sorted(
                struct.unpack_from("<4I", raw, 28 + 16 * ((start + i * stride) % n))
                for i in range(min(12, n))
            )
        )
        return Frame(profile, tick, raw, edges=edges, population=n)
    if profile == "life":
        magic, w, h, boundary, at = struct.unpack_from("<8sIIIQ", raw)
        require(
            magic == b"BSLIFE01"
            and boundary <= 1
            and len(raw) == 28 + w * h
            and max(memoryview(raw)[28:], default=0) <= 1,
            "Invalid Life frame",
        )
    else:
        magic, w, h, at = struct.unpack_from("<8s3I", raw)
        boundary = 1
        require(
            profile == "field" and magic == b"BSGRAY01" and len(raw) == 36 + 8 * w * h,
            "Invalid field frame",
        )
        require(
            all(math.isfinite(v) for (v,) in struct.iter_unpack("<f", memoryview(raw)[36:])),
            "Nonfinite field",
        )
    require(w and h and at == tick, "Invalid spatial dimensions or clock")
    return Frame(profile, tick, raw, w, h, bool(boundary))


def frame_path(root, row, tick):
    require(
        re.fullmatch("[a-f0-9]{64}", row["attempt"])
        and re.fullmatch("[a-f0-9]+", row["run"])
        and type(row["ordinal"]) is int
        and row["ordinal"] > 0
        and type(tick) is int
        and tick >= 0,
        "Invalid frame identity",
    )
    return (
        Path(root)
        / "attempts"
        / row["attempt"]
        / "result/runs"
        / row["run"]
        / "attempts"
        / str(row["ordinal"])
        / "output"
        / f"{tick}.{EXTENSIONS[row['profile']]}"
    )


def read_frame(root, row, tick):
    path = frame_path(root, row, tick)
    require(
        path.is_file()
        and path.resolve().is_relative_to(Path(root).resolve())
        and not path.is_symlink(),
        "Missing spatial frame",
    )
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    require(
        hashlib.sha256(raw).hexdigest() == row["frames"][str(tick)], "Spatial frame digest mismatch"
    )
    return decode(row["profile"], raw, tick, row["seed"])
