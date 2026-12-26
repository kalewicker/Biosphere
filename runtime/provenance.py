"""Bounded replay of native CPU attempts and versioned logical state dependencies."""

import json
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from .plan import digest, encode, file_id, require

LIMIT = 50_000
FORMAT = "biosphere.provenance.v1"


def read(path):
    return json.loads(path.read_bytes())


def one(items, message="expected one matching run or attempt, specify --run"):
    items = list(items)
    require(len(items) == 1, message)
    return items[0]


def replay(binary, campaign, selector):
    lock = read(campaign / "study.lock.json")
    summary = read(campaign / "reports/summary.json")
    kind = {"life": "life", "field": "field", "hypergraph": "hg"}[lock["profile"]]
    require(
        summary["backend"] == "cpu" and summary["campaign_id"] == lock["campaign_id"],
        "expected a matching CPU campaign",
    )
    run = one(
        r for r in lock["jobs"] if selector is None or selector in (r["run_id"], r["treatment"])
    )
    rid = run["run_id"]
    report = one(r for r in summary["runs"] if r["run_id"] == rid)
    attempt = one(
        a
        for a in summary["attempts"]
        if a["run_id"] == rid
        and (a["selected"] or (report["state"] == "stopped" and a["reason"] == "edge_capacity"))
    )
    require(
        re.fullmatch("[0-9a-f]{64}", rid)
        and type(attempt["ordinal"]) is int
        and attempt["path"] == f"runs/{rid}/attempts/{attempt['ordinal']}",
        "invalid attempt path",
    )
    folder = campaign / attempt["path"]
    job = read(folder / "input.json")
    outcome = read(folder / "outcome.json")
    model = lock["models"][run["model_sha256"]]
    require(
        all(report[k] == v for k, v in run.items())
        and all(attempt[k] == v for k, v in outcome.items())
        and report["state"] == outcome["state"] in ("completed", "stopped")
        and job["run_id"] == rid
        and job["attempt_id"] == outcome["attempt_id"]
        and job["seed"] == run["seed"]
        and job["model"] == model
        and job["binary_sha256"] == lock["binary_sha256"]
        and job.get("branch") == run.get("branch")
        and job.get("backend", "cpu") == "cpu"
        and job["record"] == lock["recipe"]["record"]
        and job["stop"] == lock["recipe"]["execution"]["stop"]["at"],
        "attempt does not match locked run",
    )
    restore = lock.get("restore")
    require(
        job.get("restore")
        == (
            {"parent": restore["parent"], "tick": restore["tick"], "sha256": restore["hashes"][rid]}
            if restore
            else None
        ),
        "restore mismatch",
    )
    params = model["parameters"]
    stop = job["stop"]
    require(0 < stop <= 256, "trace horizon exceeds budget")
    if kind == "hg":
        n = len(model["initial"]["edges"])
        require(
            n <= params["edge_cap"] <= 4096
            and (params["rule"] == "double_live" or n * n * stop <= LIMIT),
            "graph trace exceeds budget",
        )
    else:
        require(
            3 <= params["width"] <= LIMIT
            and 3 <= params["height"] <= LIMIT
            and params["width"] * params["height"] * (stop + 1) <= LIMIT,
            "grid trace exceeds budget",
        )
    out = folder / "output"
    for key in ("evidence", "result"):
        require(
            file_id(out / (key + ".json")) == outcome[key + "_sha256"], "evidence digest mismatch"
        )
    evidence = read(out / "evidence.json")
    require(evidence["backend"] == "cpu", "expected CPU evidence")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "output"
        dest.mkdir()
        env = os.environ.copy()
        env.pop("BIOSPHERE_WRITER_POLICY", None)
        result = subprocess.run(
            [binary, kind, folder / "input.json", dest],
            env=env,
            check=False,
            capture_output=True,
            timeout=60,
        )
        require(result.returncode == 0, "traced worker failed " + result.stderr.decode()[:500])
        files = [f for f in dest.iterdir() if f.name != "writer.json"]
        for f in files:
            require(f.read_bytes() == (out / f.name).read_bytes(), "replay mismatch in " + f.name)
    source = {
        "campaign": lock["campaign_id"],
        "run": rid,
        "attempt": job["attempt_id"],
        "evidence": outcome["evidence_sha256"],
        "worker": job["binary_sha256"],
        "start": evidence["start"],
        "through": evidence.get("end", job["stop"]),
        "reason": outcome["reason"],
        "verified_files": len(files),
    }
    return kind, job, restore, source, out, evidence, result.stdout.decode().splitlines()


class Graph:
    def __init__(self, kind, origin):
        self.kind = kind
        self.origin = origin
        self.root = digest(origin)
        self.events = []
        self.state = {}
        self.sources = []

    def output(self, ref):
        return self.events[ref[0]]["writes"][ref[1]]

    def emit(self, key, reads, outputs, destroyed=(), decisions=None):
        """Outputs contain (storage site, value, lifetime or 'birth'). None reads are fixed zero."""
        require(len(self.events) < LIMIT, "event budget exceeded")
        inputs = [self.output(ref)["version"] if ref is not None else None for ref in reads]
        # Site addresses are local. Split children are named by slot within the event.
        eid = digest([FORMAT, self.root, key, inputs, [v for _, v, _ in outputs], decisions])
        writes = []
        refs = {}
        for slot, (site, value, entity) in enumerate(outputs):
            version = digest([eid, slot])
            if key[1] == "set_cell" and self.output(reads[0])["value"] == value:
                # The journal event remains the producer. Its semantic input passes through.
                version = inputs[0]
            write = {"site": site, "value": value, "version": version}
            if entity == "birth":
                entity = digest(["birth", eid, slot])
                write["created"] = True
            if entity is not None:
                write["entity"] = entity
            writes.append(write)
            refs[site] = [len(self.events), slot]
        event = {
            "key": key,
            "id": eid,
            "reads": reads,
            "writes": writes,
            "destroyed": list(destroyed),
        }
        if decisions is not None:
            event["decisions"] = decisions
        self.events.append(event)
        return refs

    def cell(self, tick, op, i, reads, value):
        old = self.output(self.state[i]).get("entity") if i in self.state else None
        entity = (old or "birth") if self.kind == "life" and value else None
        return self.emit(
            [tick, op, i], reads, [(i, value, entity)], [old] if old and not entity else []
        )

    def grid(self, job, out, lines, end):
        start = job.get("restore", {}).get("tick", 0)
        p = job["model"]["parameters"]
        size = p["width"] * p["height"]
        life = self.kind == "life"
        if "branch" in job:
            for cmd in read(out / "journal.json")["commands"]:
                i = cmd["y"] * p["width"] + cmd["x"]
                require(
                    self.output(self.state[i])["value"] == cmd["old"], "edit precondition mismatch"
                )
                self.state.update(self.cell(start, "set_cell", i, [self.state[i]], cmd["new"]))
        require(len(lines) == size * (job["stop"] - start + 1), "incomplete grid trace")
        for i in range(size):
            row = lines[i].split()
            require(row[0] == "init", "missing initial state")
            value = int(row[1]) if life else list(map(int, row[1:]))
            if "restore" in job:
                require(self.output(self.state[i])["value"] == value, "restored state mismatch")
            else:
                self.state.update(self.cell(0, "init", i, [], value))
        for t in range(start + 1, end + 1):
            new = {}
            for i in range(size):
                row = lines[(t - start) * size + i].split()
                count = 8 if life else 5
                require(
                    row[count] == self.kind and int(row[count + 1]) == i, "unexpected update order"
                )
                sites = list(map(int, row[:count])) + ([i] if life else [])
                refs = [None if j == -1 else self.state[j] for j in sites]
                value = int(row[-1]) if life else list(map(int, row[-2:]))
                new.update(self.cell(t, self.kind, i, refs, value))
            self.state = new

    def graph(self, job, out, lines, end, evidence):
        start = evidence["start"]
        raw = (out / f"{start}.hg").read_bytes()
        edges = list(struct.iter_unpack("<IIII", raw[28:]))
        if "restore" not in job:
            for ordinal, (site, *nodes) in enumerate(edges):
                self.state.update(self.emit([0, "init", ordinal], [], [(site, nodes, "birth")]))
        require(
            [(site, *self.output(ref)["value"]) for site, ref in self.state.items()] == edges,
            "restored edges mismatch",
        )
        grow = evidence["rule"] == "double_live"
        pos = 0
        for t in range(start + 1, end + 1):
            new = {}
            if grow:
                for site, ref in self.state.items():
                    op, parent, a, b, *nodes = lines[pos].split()
                    pos += 1
                    old = self.output(ref)
                    require(
                        op == "split"
                        and int(parent) == site
                        and list(map(int, nodes)) == old["value"],
                        "invalid split",
                    )
                    entity = old["entity"]
                    new.update(
                        self.emit(
                            [t, "split", entity],
                            [ref],
                            [(int(x), old["value"], "birth") for x in (a, b)],
                            [entity],
                        )
                    )
            else:
                decisions = []
                while not lines[pos].startswith("edge "):
                    op, left, right = lines[pos].split()
                    decisions.append([op, int(left), int(right)])
                    pos += 1
                outputs = []
                for site, ref in self.state.items():
                    op, address, *nodes = lines[pos].split()
                    pos += 1
                    require(op == "edge" and int(address) == site, "unexpected edge order")
                    outputs.append((site, list(map(int, nodes)), self.output(ref)["entity"]))
                committed = t <= evidence["end"]
                new = self.emit(
                    [t, "swap" if committed else "quiescence", 0],
                    list(self.state.values()),
                    outputs if committed else [],
                    decisions=decisions,
                )
                if not committed:
                    break
            self.state = new
        if end >= evidence["end"] and (grow or end >= start + len(evidence["decisions"])):
            require(pos == len(lines), "unconsumed graph trace")


def build(binary, campaign, selector, parents, until=None):
    kind, job, restore, source, out, evidence, lines = replay(binary, campaign, selector)
    model = dict(job["model"])
    if kind == "hg":
        model["parameters"] = {k: v for k, v in model["parameters"].items() if k != "edge_cap"}
        if model["parameters"]["rule"] == "double_live":
            # The single seed is identified by contents, independent of allocator offset.
            model["initial"] = [e["nodes"] for e in model["initial"]["edges"]]
    origin = {"model": model, "seed": job["seed"]}
    if restore:
        require(parents, "provide --parent for each restore, nearest first")
        start = restore["tick"]
        graph = build(
            binary, parents[0], restore.get("parent_run", source["run"]), parents[1:], start
        )
        last = graph.sources[-1]
        require(
            graph.origin == origin
            and last["campaign"] == restore["parent"]
            and last["checkpoint"] == job["restore"]["sha256"]
            and ("branch" not in job or last["attempt"] == job["branch"]["parent_attempt"]),
            "parent lineage mismatch",
        )
    else:
        require(not parents, "unexpected extra parent")
        graph = Graph(kind, origin)
    if until is not None:
        checkpoint = file_id(out / f"{until}.{kind}")
        require(checkpoint == evidence["sha256"][str(until)], "parent checkpoint mismatch")
        source.update(through=until, checkpoint=checkpoint)
    if kind == "hg" and evidence["rule"] == "double_live":
        source["lineage"] = evidence.get("lineage", "truncated")
    graph.sources.append(source)
    if kind == "hg":
        end = (
            evidence["end"]
            if evidence["rule"] == "double_live"
            else evidence["start"] + len(evidence["decisions"])
        )
        graph.graph(job, out, lines, until if until is not None else end, evidence)
    else:
        graph.grid(job, out, lines, until if until is not None else job["stop"])
    return graph


def load(path):
    data = read(path)
    seal = data["sha256"]
    require(digest(data["origin"]) == data["root"], "invalid trace origin")
    require(
        data["format"] == FORMAT
        and seal == digest({k: v for k, v in data.items() if k != "sha256"}),
        "invalid trace digest or format",
    )
    events = data["events"]
    require(len(events) <= LIMIT, "event budget exceeded")
    keys = set()
    for i, event in enumerate(events):
        key = tuple(event["key"])
        require(key not in keys, "duplicate event address")
        keys.add(key)
        for ref in event["reads"]:
            if ref is not None:
                j, k = ref
                require(
                    0 <= j < i and 0 <= k < len(events[j]["writes"]), "invalid producer reference"
                )
    return data


def sliced(data, selector, direction):
    events = data["events"]
    index = one((i for i, e in enumerate(events) if selector in (str(i), e["id"])), "unknown event")
    members = {index}
    if direction == "forward":
        for i in range(index + 1, len(events)):
            if any(ref and ref[0] in members for ref in events[i]["reads"]):
                members.add(i)
    else:
        for i in range(index, -1, -1):
            if i in members:
                members.update(r[0] for r in events[i]["reads"] if r)
    indices = sorted(members)
    return {
        "direction": direction,
        "event": index,
        "indices": indices,
        "trace": data["sha256"],
        "window": [events[indices[0]]["key"][0], events[indices[-1]]["key"][0]],
        "instrumentation": data["instrumentation"],
        "external_reads": sum(
            1 for i in indices for ref in events[i]["reads"] if ref and ref[0] not in members
        ),
        "fixed_zero_reads": sum(events[i]["reads"].count(None) for i in indices),
        "dropped_edges": 0,
        "unresolved_inputs": 0,
    }


def correspond(left, right):
    require(left["root"] == right["root"], "incompatible origins")

    def addresses(trace):
        return {tuple(e["key"]): i for i, e in enumerate(trace["events"])}

    def births(trace):
        return {w["entity"] for e in trace["events"] for w in e["writes"] if w.get("created")}

    a, b = addresses(left), addresses(right)
    changed = []
    ranges = []
    for key, i in a.items():
        if key not in b:
            continue
        j = b[key]
        x, y = left["events"][i], right["events"][j]
        if x["id"] == y["id"]:
            if (
                ranges
                and ranges[-1]["left"] + ranges[-1]["length"] == i
                and ranges[-1]["right"] + ranges[-1]["length"] == j
            ):
                ranges[-1]["length"] += 1
            else:
                ranges.append({"left": i, "right": j, "length": 1})
        else:
            changed.append(
                {
                    "left": i,
                    "right": j,
                    "key": key,
                    "value_changed": [w["value"] for w in x["writes"]]
                    != [w["value"] for w in y["writes"]],
                    "identity_changed": [w.get("entity") for w in x["writes"]]
                    != [w.get("entity") for w in y["writes"]],
                }
            )
    l, r = births(left), births(right)
    return {
        "left": left["sha256"],
        "right": right["sha256"],
        "identical": sum(span["length"] for span in ranges),
        "identical_ranges": ranges,
        "changed": changed,
        "left_only": [i for k, i in a.items() if k not in b],
        "right_only": [i for k, i in b.items() if k not in a],
        "births": {"shared": len(l & r), "left_only": sorted(l - r), "right_only": sorted(r - l)},
    }


def execute(args):
    if args.action == "slice":
        return sliced(load(args.trace), args.event, args.direction)
    if args.action == "correspond":
        return correspond(load(args.left), load(args.right))
    require(not args.export.exists(), "trace export already exists")
    require(len(args.parent) <= 8, "at most eight parents")
    binary = args.bin / "biosphere-trace"
    graph = build(binary, args.campaign, args.run, args.parent)
    data = {
        "format": FORMAT,
        "root": graph.root,
        "origin": graph.origin,
        "instrumentation": {"life": "cell", "field": "cell_uv", "hg": "split_or_ordered_batch"}[
            graph.kind
        ],
        "engine": graph.kind,
        "events": graph.events,
        "sources": graph.sources,
        "recorder": file_id(binary),
    }
    if graph.sources[-1].get("lineage") == "complete":
        from .lineage import correspondence

        data["birth_ids"] = correspondence(graph.events)
    data["sha256"] = digest(data)
    payload = encode(data) + "\n"
    with args.export.open("x") as f:
        f.write(payload)
    return {"sha256": data["sha256"], "events": len(graph.events), "sources": graph.sources}
