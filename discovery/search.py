"""Bounded search with counter-addressed proposals and cohort-ordered feedback."""

import math
from copy import deepcopy

from runtime.design import expand
from runtime.event_rng import Stream
from runtime.plan import digest, encode, integer, name, require

from . import descriptors

ADAPTIVE = {"curiosity", "evolutionary", "novelty", "quality_diversity"}
VERSION = "biosphere.search.v1"


def validate(row):
    require(
        isinstance(row, dict)
        and row.keys() == {"id", "validity", "outcomes", "uncertainty", "costs", "evidence"},
        "invalid search result",
    )
    name(row["id"])
    validity = row["validity"]
    require(
        isinstance(validity, dict) and validity and all(type(v) is bool for v in validity.values()),
        "expected validity flags",
    )
    for field in ("outcomes", "costs", "uncertainty"):
        data = row[field]
        require(
            isinstance(data, dict)
            and all(
                name(k) and descriptors.numeric(v) and (field == "outcomes" or v >= 0)
                for k, v in data.items()
            ),
            "invalid " + field,
        )
    require(
        row["costs"] and row["uncertainty"].keys() <= row["outcomes"].keys(),
        "missing costs or unknown uncertainty",
    )
    require(
        isinstance(row["evidence"], list)
        and row["evidence"]
        and all(isinstance(v, str) and v for v in row["evidence"]),
        "missing evidence",
    )
    require(len(encode(row)) <= 16384, "oversized result")


def target(seed, cohort, descriptor, scale):
    ids = scale["training_ids"]
    rng = Stream(seed, "curiosity", "search")
    key = ids[rng.bounded(cohort, "target", 0, len(ids))]
    return {"id": key, "point": descriptors.normalize(descriptor["training"][key], scale)}


def progress(point, goal, archive, parent, tolerance):
    distance = math.dist(point, goal["point"])
    baseline = math.dist(archive[parent], goal["point"]) if parent else None
    novelty = min((math.dist(point, p) for p in archive.values()), default=None)
    return {
        "distance": distance,
        "progress": None if baseline is None else baseline - distance,
        "novelty": novelty,
        "status": "hit" if distance <= tolerance else "miss",
    }


class Search:
    def __init__(self, spec):
        require(
            isinstance(spec, dict) and len(encode(spec)) <= 262144, "invalid search specification"
        )
        self._spec = deepcopy(spec)
        method = self.method = spec["method"]
        require(method in ADAPTIVE | {"grid", "random", "latin"}, "unknown search method")
        fields = {"method", "axes", "seed", "count", "cohort", "objective"}
        self.objective = name(spec["objective"])
        self.limit = integer(spec["count"], 1, 1024)
        self.width = integer(spec["cohort"], 1, self.limit)
        self._rng = Stream(spec["seed"], "mutation", "search")
        if method in ADAPTIVE:
            fields.add("parents")
            integer(spec["parents"], 1, self.width)
            require(self.limit % self.width == 0, "expected complete adaptive cohorts")
        self._scale = None
        if method in ("novelty", "quality_diversity", "curiosity"):
            fields.add("descriptor")
            self._scale = descriptors.fit(spec["descriptor"])
            if method == "curiosity":
                fields.add("tolerance")
                require(
                    descriptors.numeric(spec.get("tolerance")) and spec["tolerance"] >= 0,
                    "invalid goal tolerance",
                )
                require(self.limit > self.width, "curiosity needs a bootstrap and a target cohort")
            elif method == "novelty":
                fields.add("k")
                integer(spec["k"], 1, self.width - 1)
            else:
                fields.add("bins")
                self._edges = descriptors.bin_edges(self._spec["bins"], self._scale)
        require(spec.keys() == fields, "unexpected search settings")
        design = {
            "recipe": "",
            "axes": spec["axes"],
            "method": "random" if method in ADAPTIVE else method,
        }
        if method != "grid":
            design.update(count=self.limit, seed=spec["seed"])
        self._base = [t["overrides"] for t in expand(design)]
        require(len(self._base) == self.limit, "grid count must match Cartesian product")
        self._mutable = [
            k
            for k, a in sorted(spec["axes"].items())
            if method in ADAPTIVE and (a["kind"] != "categorical" or len(a["values"]) > 1)
        ]
        require(method not in ADAPTIVE or self._mutable, "no mutable axes")
        self._context = None
        self._issued = {}
        self._seen = {}
        self._results = {}
        self._batch = []
        self._rounds = []
        self._parents = []
        self._archive = {}
        self._champions = {}
        self.stop = None

    def _vector(self, i):
        if not self._parents:
            return self._base[i], None, None
        parent = self._parents[(i % self.width) % len(self._parents)]
        values = dict(self._issued[parent]["values"])
        axis = self._mutable[self._rng.bounded(i, parent, 0, len(self._mutable))]
        value = self._base[i][axis]
        spec = self._spec["axes"][axis]
        if value == values[axis]:
            if spec["kind"] == "categorical":
                options = spec["values"]
                value = options[(options.index(value) + 1) % len(options)]
            else:
                value = spec["min"] if value != spec["min"] else spec["max"]
        values[axis] = value
        return values, parent, axis

    def propose(self, count, context):
        """Issue unused slots up to the next barrier. Restore outstanding work via pending()."""
        integer(count, 1, 1024)
        require(
            isinstance(context, dict) and len(encode(context)) <= 65536, "invalid search context"
        )
        if self._context is None:
            self._context = deepcopy(context)
            self._identity = digest([VERSION, self._spec, context])
        require(encode(context) == encode(self._context), "search context changed")
        if self.stop:
            return []
        proposals = []
        for _ in range(min(count, self.width - len(self._batch), self.limit - len(self._issued))):
            i = len(self._issued)
            values, parent, axis = self._vector(i)
            key = digest([self._identity, i, parent, values])
            point = digest(values)
            item = {
                "id": key,
                "ordinal": i,
                "cohort": len(self._rounds),
                "values": values,
                "parent": parent,
                "mutation": axis,
                "duplicate_of": self._seen.get(point),
            }
            if self.method == "curiosity":
                item["target"] = (
                    self._rounds[-1]["decision"]["next_target"] if self._rounds else None
                )
            self._seen.setdefault(point, key)
            self._issued[key] = item
            self._batch.append(key)
            proposals.append(item)
        return deepcopy(proposals)

    def pending(self):
        return deepcopy([self._issued[k] for k in self._batch if k not in self._results])

    def _rank(self, results):
        scores = {}
        excluded = {}
        points = {}
        entries = {}
        for row in results:
            key = row["id"]
            out = row["outcomes"]
            if not all(row["validity"].values()):
                excluded[key] = "invalid"
                continue
            if self.objective not in out:
                excluded[key] = "missing_objective"
                continue
            if self._scale:
                point = descriptors.normalize(out, self._scale)
                if point is None:
                    excluded[key] = "incomplete_descriptor"
                    continue
                points[key] = point
            if self.method == "quality_diversity":
                position = descriptors.cell(points[key], self._edges)
                if position is None:
                    excluded[key] = "outside_bins"
                    continue
                entries[key] = (position, out[self.objective])
            scores[key] = out[self.objective]
        neighbors = {}
        history = []
        archive = self._archive
        champions = self._champions
        if self.method == "curiosity":
            cohort = len(self._rounds)
            goal = self._rounds[-1]["decision"]["next_target"] if cohort else None
            attempts = {}
            if goal:
                for key in sorted(self._batch):
                    attempts[key] = (
                        {"status": "invalid", "reason": excluded[key]}
                        if key in excluded
                        else progress(
                            points[key],
                            goal,
                            archive,
                            self._issued[key]["parent"],
                            self._spec["tolerance"],
                        )
                    )
            archive = {**archive, **points}
            next_goal = (
                target(self._spec["seed"], cohort + 1, self._spec["descriptor"], self._scale)
                if len(self._issued) < self.limit
                else None
            )
            scores = (
                {k: -math.dist(p, next_goal["point"]) for k, p in archive.items()}
                if next_goal
                else {}
            )
        elif self.method == "novelty":
            archive = {**archive, **points}
            scores = {}
            for key in points:
                found = descriptors.nearest(key, archive, self._spec["k"])
                if found is None:
                    excluded[key] = "insufficient_neighbors"
                else:
                    scores[key] = found["score"]
                    neighbors[key] = found["neighbors"]
        elif self.method == "quality_diversity":
            champions, history = descriptors.compete(champions, entries, len(self._rounds))
            scores = {v["id"]: v["score"] for v in champions.values()}
        ranking = sorted(scores, key=lambda k: (-scores[k], k))
        parents = ranking[: self._spec.get("parents", 0)]
        stop = None
        if len(self._issued) == self.limit:
            stop = "exhausted"
        elif self.method in ADAPTIVE and len(parents) < self._spec["parents"]:
            stop = "insufficient_parents"
        decision = {
            "scores": scores,
            "ranking": ranking,
            "parents": parents,
            "excluded": excluded,
            "points": points,
            "neighbors": neighbors,
            "replacements": history,
            "stop": stop,
        }
        if self.method == "curiosity":
            decision.update(target=goal, attempts=attempts, next_target=next_goal)
        return decision, archive, champions

    def observe(self, ordered_results):
        """Validate the whole delivery before changing state. Exact redelivery is harmless."""
        require(
            isinstance(ordered_results, list) and len(ordered_results) <= 1024,
            "invalid result delivery",
        )
        received = dict(self._results)
        for row in ordered_results:
            validate(row)
            key = row["id"]
            require(key in self._issued, "unknown candidate")
            require(
                key not in received or encode(received[key]) == encode(row), "conflicting result"
            )
            received[key] = deepcopy(row)
        if (
            self._batch
            and (len(self._batch) == self.width or len(self._issued) == self.limit)
            and all(k in received for k in self._batch)
        ):
            results = [received[k] for k in sorted(self._batch)]
            decision, self._archive, self._champions = self._rank(results)
            self._parents = decision["parents"]
            self.stop = decision["stop"]
            self._rounds.append(
                {
                    "proposals": [self._issued[k] for k in self._batch],
                    "results": results,
                    "decision": decision,
                }
            )
            self._batch = []
            self._results = received
            return deepcopy(decision)
        self._results = received
        return None

    def save_state(self):
        state = {
            "schema": VERSION,
            "spec": self._spec,
            "context": self._context,
            "scale": self._scale,
            "rounds": self._rounds,
            "pending": [self._issued[k] for k in self._batch],
            "received": [self._results[k] for k in sorted(self._batch) if k in self._results],
            "champions": [{"cell": list(k), **v} for k, v in sorted(self._champions.items())],
            "stop": self.stop,
        }
        return deepcopy(dict(state, sha256=digest(state)))

    @classmethod
    def restore_state(cls, state, expected=None):
        require(isinstance(state, dict) and state.get("schema") == VERSION, "invalid search state")
        require(expected is None or expected == state["sha256"], "unexpected search head")
        require(
            digest({k: v for k, v in state.items() if k != "sha256"}) == state["sha256"],
            "invalid search checksum",
        )
        search = cls(state["spec"])
        require(len(state["rounds"]) <= search.limit, "too many rounds")
        context = state["context"]
        for entry in state["rounds"]:
            search.propose(len(entry["proposals"]), context)
            search.observe(entry["results"])
        if state["pending"]:
            search.propose(len(state["pending"]), context)
            search.observe(state["received"])
        require(encode(search.save_state()) == encode(state), "search replay mismatch")
        return search
