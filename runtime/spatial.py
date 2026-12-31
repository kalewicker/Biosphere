"""Read-only orthographic inspection of scalar volumes and SUB11 evidence."""

import json
import math
from dataclasses import dataclass
from itertools import product

from engines.mesh.solver import Mesh

from .plan import digest, encode, integer, require, unique


def dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


class Camera:
    def __init__(self, bounds, width, height, yaw, pitch):
        lo, hi = bounds
        self.center = tuple(a + (b - a) / 2 for a, b in zip(lo, hi, strict=True))
        self.cx, self.cy = width / 2, height / 2
        self.scale = max(1, min(width, height) - 84) / math.dist(lo, hi)
        y, p = math.radians(yaw), math.radians(pitch)
        c, s = math.cos(y), math.sin(y)
        self.right = (c, s, 0)
        self.up = (-s * math.sin(p), c * math.sin(p), math.cos(p))
        self.normal = (s * math.cos(p), -c * math.cos(p), math.sin(p))

    def project(self, point):
        offset = [x - y for x, y in zip(point, self.center, strict=True)]
        return self.cx + self.scale * dot(self.right, offset), self.cy - self.scale * dot(
            self.up, offset
        )

    def intersect(self, x, y, axis, depth):
        # A ray parallel to a slice cannot identify a unique cell.
        if abs(self.normal[axis]) < 1e-8:
            return None
        u, v = (x - self.cx) / self.scale, (self.cy - y) / self.scale
        origin = [self.center[i] + u * self.right[i] + v * self.up[i] for i in range(3)]
        t = (depth - origin[axis]) / self.normal[axis]
        return tuple(origin[i] + t * self.normal[i] if i != axis else depth for i in range(3))


def finite(x):
    require(type(x) in (int, float) and -1e100 <= x <= 1e100, "Expected finite volume scalar")
    return float(x)


class Volume:
    def __init__(self, doc):
        require(
            isinstance(doc, dict)
            and set(doc) == {"schema", "shape", "origin", "spacing", "units", "values"}
            and doc["schema"] == "biosphere.volume.v1",
            "Expected volume.v1",
        )
        for k in ("shape", "origin", "spacing"):
            require(isinstance(doc[k], list) and len(doc[k]) == 3, "Expected three axes")
        self.shape = tuple(integer(x, 1, 128) for x in doc["shape"])
        n = math.prod(self.shape)
        require(
            isinstance(doc["values"], list) and len(doc["values"]) == n <= 262144,
            "Invalid volume size",
        )
        self.origin = tuple(map(finite, doc["origin"]))
        self.spacing = tuple(map(finite, doc["spacing"]))
        require(
            all(
                s >= 1e-100 and s > 16 * math.ulp(o)
                for o, s in zip(self.origin, self.spacing, strict=True)
            ),
            "Invalid or unresolved voxel spacing",
        )
        require(max(self.spacing) / min(self.spacing) <= 1e6, "Unresolved voxel aspect ratio")
        self.units = doc["units"]
        require(
            isinstance(self.units, str) and 0 < len(self.units.strip()) <= 64,
            "Expected scalar units",
        )
        self.values = tuple(None if v is None else finite(v) for v in doc["values"])
        valid = [v for v in self.values if v is not None]
        require(valid, "No finite voxels")
        self.extent = min(valid), max(valid)
        self.bounds = self.origin, self.world(self.shape)
        self.sha = digest(doc)

    def world(self, ijk):
        return tuple(self.origin[i] + ijk[i] * self.spacing[i] for i in range(3))

    def index(self, ijk):
        i, j, k = ijk
        return (k * self.shape[1] + j) * self.shape[0] + i

    def depth(self, axis, level):
        integer(level, 0, self.shape[axis] - 1)
        return self.origin[axis] + (level + 0.5) * self.spacing[axis]

    def cells(self, axis, level):
        depth = self.depth(axis, level)
        a, b = [i for i in range(3) if i != axis]
        for u, v in product(range(self.shape[a]), range(self.shape[b])):
            ijk = [0, 0, 0]
            ijk[axis], ijk[a], ijk[b] = level, u, v
            key = self.index(ijk)
            points = []
            for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                ijk[a], ijk[b] = u + du, v + dv
                point = list(self.world(ijk))
                point[axis] = depth
                points.append(tuple(point))
            yield key, points, self.values[key]

    def pick(self, camera, x, y, axis, level):
        depth = self.depth(axis, level)
        point = camera.intersect(x, y, axis, depth)
        if point is None:
            return None
        ijk = []
        for i in range(3):
            q = (point[i] - self.origin[i]) / self.spacing[i]
            if abs(q - round(q)) < 1e-9:
                q = round(q)
            if not 0 <= q < self.shape[i]:
                return None
            ijk.append(math.floor(q))
        ijk[axis] = level
        key = self.index(ijk)
        return {
            "id": key,
            "ijk": tuple(ijk),
            "depth": depth,
            "center": self.world([k + 0.5 for k in ijk]),
            "value": self.values[key],
            "units": self.units,
        }


def clipped(points, axis, limit):
    if limit is None:
        return points
    result = []
    prev = points[-1]
    for cur in points:
        if min(prev[axis], cur[axis]) < limit < max(prev[axis], cur[axis]):
            t = (limit - prev[axis]) / (cur[axis] - prev[axis])
            result.append(tuple(a + t * (b - a) for a, b in zip(prev, cur, strict=True)))
        if cur[axis] <= limit:
            result.append(cur)
        prev = cur
    return result


@dataclass(frozen=True)
class Triangle:
    vertices: tuple
    mask: int

    def barycentric(self, point):
        (x, y, _), (bx, by, _), (cx, cy, _) = self.vertices
        det = (bx - x) * (cy - y) - (by - y) * (cx - x)
        if self.mask == 1 or not det:
            return None
        px, py = point[0] - x, point[1] - y
        u = (px * (cy - y) - py * (cx - x)) / det
        v = ((bx - x) * py - (by - y) * px) / det
        weights = (1 - u - v, u, v)
        return weights if min(weights) >= -1e-10 else None

    def normal(self):
        (x, y, _), (bx, by, _), (cx, cy, _) = self.vertices
        return 0 if self.mask == 1 else (1 if (bx - x) * (cy - y) > (by - y) * (cx - x) else -1)


class Surface:
    def __init__(self, report, rejected=False):
        self.sha = digest(report)
        frame = report["failure"] if rejected else report["state"]
        require(frame, "No rejected projection")
        self.tick = frame["tick"]
        self.rejected = rejected
        points = [(x, y, 0.0) for x, y in frame["positions"]]
        mask = (frame if rejected else report["geometry"])["face_mask"]
        self.faces = tuple(
            Triangle(tuple(points[i] for i in face), m)
            for face, m in zip(report["model"]["faces"], mask, strict=True)
        )
        self.bounds = tuple(
            tuple(fn(col) for col in zip(*points, strict=True)) for fn in (min, max)
        )
        if self.bounds[0] == self.bounds[1]:
            x, y, _ = points[0]
            self.bounds = ((x - 1, y - 1, 0), (x + 1, y + 1, 0))

    def pick(self, camera, x, y, axis, limit):
        point = camera.intersect(x, y, 2, 0)
        tolerance = math.dist(*self.bounds) * 1e-12
        if point is None or (limit is not None and point[axis] > limit + tolerance):
            return None
        # Last drawn face wins ties on shared edges or overlapping geometry.
        for key in reversed(range(len(self.faces))):
            face = self.faces[key]
            weights = face.barycentric(point)
            if weights is not None:
                return {
                    "id": key,
                    "barycentric": weights,
                    "point": point,
                    "mask": face.mask,
                    "normal": face.normal(),
                }
        return None


def load(path, binary=None):
    require(
        path.is_file() and path.stat().st_size <= 16 * 1024 * 1024, "Missing or oversized scene"
    )
    try:
        doc = json.loads(path.read_bytes(), object_pairs_hook=unique)
        require(isinstance(doc, dict), "Expected scene object")
        if doc.get("schema") == "biosphere.volume.v1":
            return "Scalar volume", Volume(doc)
        if doc.get("schema") == "biosphere.mesh.v1":
            return "Local CPU model", Mesh(doc).run()
        require(doc.get("schema") == "biosphere.mesh.report.v1", "Unknown scene schema")
        mesh = Mesh(dict(doc["model"], steps=doc["requested_steps"]))
        if "placement" in doc:
            from engines.mesh.device import execute

            replay = execute(mesh, None, binary, doc["placement"]["backend"])
        else:
            replay = mesh.run()
        require(encode(replay) == encode(doc), "Mesh report replay mismatch")
        return "Replayed report", replay
    except RecursionError as exc:
        raise ValueError("Scene nesting too deep") from exc
