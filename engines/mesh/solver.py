"""SUB11 planar triangle meshes with grouped Jacobi stretch projections."""

import math
from collections import Counter, defaultdict

from runtime.plan import digest, encode, integer, require


def scalar(value, low=-1e12, high=1e12):
    require(type(value) in (int, float) and low <= value <= high, "Out-of-range mesh scalar")
    return float(value)


def vector(value):
    require(isinstance(value, list) and len(value) == 2, "Expected planar vector")
    return [scalar(x) for x in value]


def distance(p, a, b):
    return math.hypot(p[a][0] - p[b][0], p[a][1] - p[b][1])


def area(p, face):
    a, b, c = (p[i] for i in face)
    return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2


class Mesh:
    def __init__(self, model):
        fields = {
            "schema",
            "vertices",
            "faces",
            "constraints",
            "orientation",
            "min_area",
            "min_length",
            "dt",
            "iterations",
            "steps",
        }
        require(
            isinstance(model, dict)
            and set(model) == fields
            and model["schema"] == "biosphere.mesh.v1",
            "Invalid mesh schema",
        )
        require(model["orientation"] in ("ccw", "cw"), "Expected ccw or cw")
        self.sign = 1 if model["orientation"] == "ccw" else -1
        self.min_area = scalar(model["min_area"], 1e-18)
        self.min_length = scalar(model["min_length"], 1e-12)
        self.dt = scalar(model["dt"], 1e-9, 1e6)
        self.iterations = integer(model["iterations"], 1, 128)
        self.steps = integer(model["steps"], 1, 4096)
        vertices, faces, edges = (model[k] for k in ("vertices", "faces", "constraints"))
        for items, low, high in [(vertices, 3, 4096), (faces, 1, 8192), (edges, 1, 12288)]:
            require(
                isinstance(items, list) and low <= len(items) <= high,
                "Mesh capacity exceeded or empty input",
            )
        self.inverse_mass = []
        self.initial = []
        self.velocity = []
        for v in vertices:
            require(
                isinstance(v, dict) and set(v) == {"position", "velocity", "inverse_mass", "fixed"},
                "Invalid vertex fields",
            )
            self.initial.append(vector(v["position"]))
            speed = vector(v["velocity"])
            weight = scalar(v["inverse_mass"], 0)
            require(
                type(v["fixed"]) is bool
                and v["fixed"] == (weight == 0)
                and (weight > 0 or speed == [0, 0]),
                "Fixed vertices require zero inverse mass and velocity",
            )
            self.inverse_mass.append(weight)
            self.velocity.append(speed)

        def indices(ids, n):
            require(isinstance(ids, list) and len(ids) == n, "Invalid mesh indices")
            result = tuple(integer(i, 0, len(vertices) - 1) for i in ids)
            require(len(set(result)) == n, "Repeated vertex index")
            return result

        self.faces = [indices(f, 3) for f in faces]
        require(len({tuple(sorted(f)) for f in self.faces}) == len(faces), "Duplicate triangle")
        adjacency = defaultdict(list)
        for a, b, c in self.faces:
            for i, j in ((a, b), (b, c), (c, a)):
                adjacency[min(i, j), max(i, j)].append(i < j)
        require(
            all(len(v) == len(set(v)) for v in adjacency.values()),
            "Nonmanifold or inconsistent edge winding",
        )
        require(
            {i for f in self.faces for i in f} == set(range(len(vertices))), "Unused mesh vertex"
        )
        self.edges = []
        seen = set()
        for e in edges:
            require(
                isinstance(e, dict) and set(e) == {"vertices", "rest", "group"},
                "Invalid stretch constraint",
            )
            a, b = sorted(indices(e["vertices"], 2))
            require(
                (a, b) in adjacency and (a, b) not in seen,
                "Duplicate or non-topological constraint",
            )
            seen.add((a, b))
            rest = scalar(e["rest"], self.min_length)
            require(rest > self.min_length, "Rest length below threshold")
            self.edges.append((integer(e["group"], 0, 63), a, b, rest))
        require(len(seen) == len(adjacency), "Missing triangle stretch constraint")
        self.edges.sort()
        self.groups = defaultdict(list)
        for group, a, b, rest in self.edges:
            self.groups[group].append((a, b, rest))
        passes = self.steps * self.iterations * len(self.groups)
        scans = self.steps + passes
        work = scans * (len(vertices) + len(edges) + len(faces))
        require(passes <= 4096 and work <= 2000000, "Mesh projection budget exceeded")
        self.model = dict(
            model,
            min_area=self.min_area,
            min_length=self.min_length,
            dt=self.dt,
            vertices=[
                {"position": p, "velocity": v, "inverse_mass": w, "fixed": w == 0}
                for p, v, w in zip(self.initial, self.velocity, self.inverse_mass, strict=True)
            ],
            faces=[list(f) for f in self.faces],
            constraints=[{"vertices": [a, b], "group": g, "rest": r} for g, a, b, r in self.edges],
        )
        self.model.pop("steps")
        self.identity = digest(self.model)
        self.estimate = {
            "passes": passes,
            "geometry_items": work,
            "vertices": len(vertices),
            "faces": len(faces),
            "edges": len(edges),
            "position_buffers": 3,
            "max_endpoint_corrections": 2 * max(map(len, self.groups.values())),
            "constraint_visits": self.steps * self.iterations * len(edges),
            "compact_report_bytes_bound": len(encode(self.model))
            + 1024 * len(vertices)
            + 128 * (len(edges) + len(faces))
            + 256 * passes
            + 4096,
        }
        initial = self.inspect(self.initial)
        require(not any(initial["edge_mask"]), "Zero or short initial edge")
        require(not any(initial["face_mask"]), "Degenerate or inverted initial face")

    def inspect(self, p):
        areas = [self.sign * area(p, f) for f in self.faces]
        lengths = [distance(p, a, b) for _, a, b, _ in self.edges]
        return {
            "areas": areas,
            "lengths": lengths,
            "face_mask": [1 if abs(x) <= self.min_area else 2 if x < 0 else 0 for x in areas],
            "edge_mask": [int(x <= self.min_length) for x in lengths],
        }

    def project(self, p, constraints):
        # One snapshot per group. A common relaxation preserves pairwise balance.
        degree = Counter()
        shifts = defaultdict(list)
        skipped = 0
        for a, b, rest in constraints:
            wa, wb = self.inverse_mass[a], self.inverse_mass[b]
            if wa + wb == 0:
                skipped += 1
                continue
            length = distance(p, a, b)
            error = length - rest
            for i, j, w in ((a, b, wa), (b, a, wb)):
                if w:
                    degree[i] += 1
                    shifts[i].append(
                        [w / (wa + wb) * error * ((p[j][k] - p[i][k]) / length) for k in (0, 1)]
                    )
        divisor = max(degree.values(), default=1)
        result = list(p)
        for i, parts in shifts.items():
            result[i] = [p[i][k] + math.fsum(s[k] for s in parts) / divisor for k in (0, 1)]
        return result, divisor, skipped

    def advance(self, p, v, tick, provider=None):
        trial = [
            [x + self.dt * u for x, u in zip(point, speed, strict=True)]
            for point, speed in zip(p, v, strict=True)
        ]
        trace = []

        def check(iteration, group):
            geometry = self.inspect(trial)
            vertex_mask = [int(max(map(abs, point)) > 1e12) for point in trial]
            if any(vertex_mask) or any(geometry["face_mask"]) or any(geometry["edge_mask"]):
                return {
                    "tick": tick,
                    "iteration": iteration,
                    "group": group,
                    "positions": trial,
                    "vertex_mask": vertex_mask,
                    **geometry,
                }
            return None

        if failure := check(0, None):
            return p, v, trace, failure
        for iteration in range(1, self.iterations + 1):
            for group, constraints in self.groups.items():
                if provider is None:
                    trial, divisor, skipped = self.project(trial, constraints)
                else:
                    trial, divisor, skipped = provider.project(self, trial, constraints)
                failure = check(iteration, group)
                errors = [
                    abs(distance(trial, a, b) - rest)
                    for a, b, rest in constraints
                    if self.inverse_mass[a] + self.inverse_mass[b]
                ]
                trace.append(
                    {
                        "tick": tick,
                        "iteration": iteration,
                        "group": group,
                        "divisor": divisor,
                        "fixed_pairs": skipped,
                        "max_residual": max(errors, default=0.0),
                    }
                )
                if failure:
                    return p, v, trace, failure
        velocity = [
            [(y - x) / self.dt for x, y in zip(old, new, strict=True)]
            for old, new in zip(p, trial, strict=True)
        ]
        return trial, velocity, trace, None

    def run(self, previous=None, provider=None):
        p, v = self.initial, self.velocity
        trace = []
        start = 0
        if previous is not None:
            require(
                isinstance(previous, dict) and previous.get("model_sha256") == self.identity,
                "Mesh checkpoint model mismatch",
            )
            start = integer(previous["state"]["tick"], 1, self.steps)
            replay = Mesh(dict(self.model, steps=start)).run(provider=provider)
            require(
                encode(previous) == encode(replay) and not replay["failure"],
                "Changed or rejected mesh checkpoint",
            )
            p, v = previous["state"]["positions"], previous["state"]["velocities"]
            trace = list(previous["passes"])
        failure = None
        committed = start
        for tick in range(start + 1, self.steps + 1):
            p, v, rows, failure = self.advance(p, v, tick, provider)
            trace.extend(rows)
            if failure:
                break
            committed = tick
        state = {"tick": committed, "positions": p, "velocities": v}
        report = {
            "schema": "biosphere.mesh.report.v1",
            "model": self.model,
            "model_sha256": self.identity,
            "state": state,
            "state_sha256": digest([self.identity, state]),
            "geometry": self.inspect(p),
            "requested_steps": self.steps,
            "reduction": "grouped-jacobi-max-degree-v1",
            "estimate": self.estimate,
            "passes": trace,
            "failure": failure,
        }
        if provider is not None:
            report["placement"] = provider.placement()
        return report
