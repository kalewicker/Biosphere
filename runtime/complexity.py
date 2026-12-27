"""Read-only measurements on a verified event window."""

from collections import Counter
from itertools import product

from science.measurements.construction import measure

from . import competition, lineage, segments
from .plan import digest, encode, integer, require

FORMAT = "biosphere.complexity.v1"


class Depth:
    """Longest path in producer and arbitration order, relative to the window."""

    def __init__(self):
        self.depth = {}
        self.paths = {}
        self.maximum = None
        self.timeline = []
        self.rivals = 0
        self.forwarded = {}

    def add(self, tick, events, boundary):
        for row in boundary:
            key = row["producer"]
            if key:
                self.depth[key] = 0
        peak = 0
        skipped = 0
        for event in events:
            eid = event["id"]
            require(eid not in self.depth, "duplicate event")
            parents = [w["producer"] for w in event["reads"] if w and w["producer"]]
            parents.extend(r["winner"] for r in event["rivals"])
            self.rivals += len(event["rivals"])
            require(all(key in self.depth for key in parents), "unresolved producer or rival")
            parents = [self.forwarded.get(p, p) for p in parents]
            prior = max(parents, key=self.depth.get, default=None)
            if event["key"][1] == "set_cell":
                (before,) = event["reads"]
                (change,) = event["writes"]
                after = change["after"]
                require(
                    change["before"] == before and after["site"] == before["site"],
                    "invalid edit input",
                )
                if after["value"] == before["value"]:
                    require(
                        after["version"] == before["version"]
                        and after.get("entity") == before.get("entity")
                        and not event["births"]
                        and not event["deaths"],
                        "invalid sham edit",
                    )
                    self.forwarded[eid] = prior
                    self.depth[eid] = self.depth[prior]
                    skipped += 1
                    continue
            depth = 0 if event["key"][1] == "init" else 1 + self.depth.get(prior, 0)
            self.depth[eid] = depth
            self.paths[eid] = (prior, event["key"])
            if self.maximum is None or depth > self.depth[self.maximum]:
                self.maximum = eid
            peak = max(peak, depth)
        self.timeline.append(
            {
                "tick": tick,
                "events": len(events),
                "forwarded_edits": skipped,
                "maximum": peak if len(events) > skipped else None,
            }
        )

    def result(self):
        key = self.maximum
        path = []
        while key in self.paths:
            prior, address = self.paths[key]
            path.append({"id": key, "key": address})
            key = prior
        return {
            "maximum": self.depth.get(self.maximum),
            "witness": path[::-1],
            "boundary_input": key,
            "rival_links": self.rivals,
            "timeline": self.timeline,
        }


class Life:
    """Eight-connected components and one-transition deletion of source components."""

    def __init__(self, params):
        self.w, self.h = params["width"], params["height"]
        self.wrap = params["boundary"] == "periodic"
        self.previous = {}
        self.shapes = {}
        self.work = 0

    def neighbors(self, i):
        y, x = divmod(i, self.w)
        for dx, dy in product((-1, 0, 1), repeat=2):
            if dx == dy == 0:
                continue
            a, b = x + dx, y + dy
            if self.wrap or (0 <= a < self.w and 0 <= b < self.h):
                yield (b % self.h) * self.w + (a % self.w)

    def shape(self, sites):
        # Anchor each occupied site in turn to remove translation across a seam.
        points = [divmod(i, self.w) for i in sites]
        if self.wrap:
            self.work += len(sites) ** 2
            require(self.work <= 4_000_000, "shape comparison budget exceeded")
            return min(
                sorted(((y - b) % self.h, (x - a) % self.w) for y, x in points) for b, a in points
            )
        b = min(y for y, x in points)
        a = min(x for y, x in points)
        return sorted((y - b, x - a) for y, x in points)

    def frame(self, tick, state, first):
        remaining = {k for k, w in state.items() if w["value"]}
        nodes = []
        owners = {}
        # Normal and deleted outcomes are evaluated on the exact footprint.
        for seed in sorted(remaining):
            if seed not in remaining:
                continue
            remaining.remove(seed)
            todo = [seed]
            group = {seed}
            while todo:
                k = todo.pop()
                for neighbor in self.neighbors(k):
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        todo.append(neighbor)
                        group.add(neighbor)
            ident = f"component/{tick}/{len(nodes)}"
            sites = sorted(group)
            for i in sites:
                owners[i] = ident
            shape = self.shape(sites)
            kind = digest(shape)
            self.shapes[kind] = shape
            links = set()
            lost = {}
            if not first:
                for i in sites:
                    center = self.previous.get(i)
                    inputs = Counter(
                        self.previous[j] for j in self.neighbors(i) if j in self.previous
                    )
                    count = sum(inputs.values())
                    require(
                        count == 3 or (count == 2 and center is not None), "inconsistent Life birth"
                    )
                    for p in set(inputs) | ({center} if center else set()):
                        links.add(p)
                        n = count - inputs[p]
                        if not (n == 3 or (n == 2 and center is not None and center != p)):
                            lost.setdefault(p, []).append(i)
            nodes.append(
                {
                    "id": ident,
                    "type": kind,
                    "sites": sites,
                    "links": sorted(links),
                    "parts": sorted(lost),
                    "lost_sites_on_removal": lost,
                    "continuous": any(i in self.previous for i in sites),
                }
            )
        self.previous = owners
        return nodes


def check_grid(params, engine, state, event):
    """Check complete producer geometry including the self read and boundary constants."""
    w, h = params["width"], params["height"]
    site = event["key"][2]
    y, x = divmod(site, w)
    if engine == "life":
        offsets = [(dx, dy) for dy, dx in product((-1, 0, 1), repeat=2) if dx or dy] + [(0, 0)]
    else:
        offsets = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]
    refs = []
    for dx, dy in offsets:
        a, b = x + dx, y + dy
        if params["boundary"] == "periodic" or (0 <= a < w and 0 <= b < h):
            refs.append(state[(b % h) * w + a % w])
        else:
            refs.append(None)
    require(event["reads"] == refs and len(event["writes"]) == 1, "incomplete grid dependencies")
    out = event["writes"][0]
    require(out["before"] == state[site] and out["after"]["site"] == site, "wrong grid site")
    if engine == "life":
        count = sum(v["value"] for v in refs[:-1] if v)
        alive = int(count == 3 or (count == 2 and refs[-1]["value"]))
        require(out["after"]["value"] == alive, "invalid Life update")


def analyze(plan, rows, survival):
    require(plan["level"] == "window", "full window required for dependency measurements")
    if plan["engine"] == "chemistry":
        from . import chemistry

        return chemistry.analyze(plan, rows, survival)
    model = plan["origin"]["model"]
    engine = plan["engine"]
    params = model["parameters"]
    life = Life(params) if engine == "life" else None
    growth = engine == "hg" and params["rule"] == "double_live"
    swaps = engine == "hg" and not growth
    causal = Depth()
    branch = Depth() if plan["suppress"] else None
    effects = []
    state = {}
    frames = []
    prior = {}
    vocabulary = {}
    for segment in rows:
        tick = segment["tick"]
        first = tick == plan["start"]
        events = segment["events"]
        boundary = segment.get("boundary", [])
        causal.add(tick, events, boundary)
        if first:
            state = {w["site"]: w for w in boundary}
            other = dict(state)
        if swaps:
            if first:
                if branch:
                    branch.add(tick, [], boundary)
                continue
            state, expected = competition.arbitrate(state, tick)
            require(expected["events"] == events, "ordered replay mismatch")
            if branch:
                treatment = segment["treatment"]
                if treatment.get("status") == "terminated":
                    effects.append({"tick": tick, "status": "terminated"})
                    continue
                other, alternate = competition.arbitrate(other, tick, plan["suppress"])
                require(treatment == alternate, "suppression replay mismatch")
                changed = competition.differences(expected, alternate, plan["suppress"])
                require(changed == segment["changes"], "invalid suppression comparison")
                branch.add(tick, alternate["events"], [])
                effects.append(
                    {
                        "tick": tick,
                        "changed_candidates": changed,
                        "changed_edge_values": [
                            i for i in state if state[i]["value"] != other[i]["value"]
                        ],
                    }
                )
            continue
        if not first:
            if growth:
                require(
                    len(events) == len(state)
                    and {e["reads"][0]["site"] for e in events} == state.keys(),
                    "incomplete split batch",
                )
            for e in events:
                if growth:
                    (parent,) = e["reads"]
                    require(parent == state[parent["site"]], "stale input")
                    expected = [c["birth_id"] for c in lineage.children(parent["birth_id"])]
                    require(
                        e["births"] == expected == [w["after"]["birth_id"] for w in e["writes"]]
                        and e["deaths"] == [parent["birth_id"]]
                        and all(w["after"]["value"] == parent["value"] for w in e["writes"]),
                        "invalid split",
                    )
                else:
                    check_grid(params, engine, state, e)
            state = {}
        for e in events:
            for write in e["writes"]:
                w = write["after"]
                require(
                    w["producer"] == e["id"]
                    and (w["site"] not in state or e["key"][1] == "set_cell"),
                    "invalid output",
                )
                state[w["site"]] = w
        if engine in ("life", "field"):
            require(len(state) == params["width"] * params["height"], "incomplete grid")
        if life:
            nodes = life.frame(tick, state, first)
            for node in nodes:
                node["causal_depth"] = max(
                    causal.depth[state[i]["producer"]] for i in node["sites"]
                )
            frames.append((tick, nodes))
        elif growth:
            parents = {e["id"]: e["reads"][0]["birth_id"] for e in events if e["reads"]}
            nodes = []
            current = {}
            for i, w in enumerate(state.values()):
                ident = f"edge/{tick}/{i}"
                current[w["birth_id"]] = ident
                kind = digest(w["value"])
                vocabulary[kind] = w["value"]
                links = [] if first else [prior[parents[w["producer"]]]]
                nodes.append(
                    {
                        "id": ident,
                        "type": kind,
                        "birth_id": w["birth_id"],
                        "causal_depth": causal.depth[w["producer"]],
                        "links": links,
                        "parts": links,
                        "continuous": False,
                    }
                )
            require(len(current) == len(nodes), "duplicate birth")
            prior = current
            frames.append((tick, nodes))
    report = {"causal_depth": causal.result()}
    if branch:
        report["ablation"] = {
            "target": plan["suppress"],
            "treatment_depth": branch.result(),
            "effects": effects,
        }
    if frames:
        report.update(measure(frames, survival))
        report["detector"] = "life.component8.translation.v1" if life else "h2.ordered_nodes.v1"
        report["vocabulary"] = life.shapes if life else vocabulary
        report["observations"] = [node for _, nodes in frames for node in nodes]
    else:
        report.update(
            reuse_depth={"status": "unsupported", "reason": "no recorded births"},
            persistent_novelty=None,
        )
    return report


def execute(args):
    integer(args.survival, 0, 256)
    with segments.verified(args.recording, args.expect) as (header, rows):
        require(header["status"] == "complete", "complete recording required")
        plan = header["plan"]
        result = analyze(plan, rows, args.survival)
    report = {
        "format": FORMAT,
        "head": header["head"],
        "start": plan["start"],
        "through": plan["through"],
        "survival_intervals": args.survival,
        "engine": plan["engine"],
        "origin_sha256": digest(plan["origin"]),
        "checkpoint_sha256": plan["checkpoints"][str(plan["start"])],
        "sources": plan["sources"],
        **result,
    }
    report["sha256"] = digest(report)
    if args.export:
        with args.export.open("x", encoding="utf-8") as f:
            f.write(encode(report) + "\n")
        summary = {
            k: report[k]
            for k in (
                "format",
                "head",
                "start",
                "through",
                "survival_intervals",
                "engine",
                "reuse_depth",
                "persistent_novelty",
                "sha256",
            )
        }
        summary["maximum_causal_depth"] = report["causal_depth"]["maximum"]
        if "ablation" in report:
            summary["suppressed"] = report["ablation"]["target"]
        return summary
    return report
