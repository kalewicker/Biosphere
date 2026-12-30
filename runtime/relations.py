"""Bounded identity-preserving views over SUB10 and verified event segments."""

import hashlib
import json
import struct
from collections import Counter

from . import segments
from .plan import integer, require


def epoch(slot):
    return max(0, (slot - 1).bit_length() - 1)


def targets(slot, count):
    if slot == 0:
        return (0, 1, 2)
    if slot == 1:
        return (2,)
    return (0, 2 * slot - 1, 2 * slot) if 2 * slot < count else ()


def arena(root):
    """Validate the entire single-law v1 arena without materializing an object graph."""
    state = root / "state.bin"
    manifest = root / "report.json"
    for path, limit in [(state, 12 * 1024**2), (manifest, 1024**2)]:
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
            "Missing or oversized recursive input",
        )
    report = json.loads(manifest.read_bytes())
    raw = state.read_bytes()
    require(
        len(raw) >= 16 and report["state_sha256"] == hashlib.sha256(raw).hexdigest(),
        "Recursive checkpoint digest mismatch",
    )
    magic, depth, n = struct.unpack_from("<8sII", raw)
    require(
        magic == b"BSRCRS01"
        and report["format"] == "BSRCRS01"
        and depth <= 18
        and depth == report["generation"]
        and n == (2 << depth) + 1 == report["nodes"]
        and len(raw) == report["checkpoint_bytes"] == 16 + 8 * n + 8 * (1 + 3 * (1 << depth)),
        "Invalid recursive extent",
    )
    pos = 16 + 4 * n
    for slot in range(n):
        require(
            struct.unpack_from("<I", raw, 16 + 4 * slot)[0] == epoch(slot),
            "Changed allocation identity",
        )
        links = targets(slot, n)
        require(struct.unpack_from("<I", raw, pos)[0] == len(links), "Changed recursive degree")
        pos += 4
        for child in links:
            require(
                struct.unpack_from("<II", raw, pos) == (child, epoch(child)),
                "Changed ordered reference",
            )
            pos += 8
    return report


class Tree:
    """One expansion per identity. Occurrence paths preserve membership order."""

    def __init__(self, report, budget):
        self.count = report["nodes"]
        self.budget = integer(budget, 1, 4096)
        self.paths = {0: (0,)}
        self.rows = {(0,): "node"}
        self.opened = set()

    def expand(self, path):
        require(self.rows.get(path) == "node", "Reference already represented")
        if path in self.opened:
            return []
        children = targets(path[-1], self.count)
        require(
            len(self.rows) + len(children) <= self.budget,
            "Display limit reached · raise the budget to expand",
        )
        result = []
        for child in children:
            branch = (*path, child)
            kind = "cycle" if child in path else "shared" if child in self.paths else "node"
            self.paths.setdefault(child, branch)
            self.rows[branch] = kind
            result.append((branch, kind))
        self.opened.add(path)
        return result


def links(event):
    """Retain read multiplicity, including rivals that also supplied a value."""
    parents = {}
    fixed = initial = 0
    for item in event.get("reads", []):
        if item is None:
            fixed += 1
        elif item["producer"] is None:
            initial += 1
        else:
            parents.setdefault(item["producer"], Counter())["read"] += 1
    for rival in event.get("rivals", []):
        parents.setdefault(rival["winner"], Counter())["rival"] += 1
    return parents, fixed, initial


def node(tick, index, event):
    return {
        "tick": tick,
        "index": index,
        "id": event["id"],
        "label": event.get("decision") or event.get("rule") or str(event["key"][1]),
    }


def interval(first, last):
    return f"tick {first}" if first == last else f"ticks {first}–{last}"


def gaps(header):
    plan = header["plan"]
    notes = []
    if plan["start"]:
        notes.append(f"Earlier ticks omitted · starts at {plan['start']}")
    if header["status"] != "complete":
        first = plan["start"] if header["last"] is None else header["last"] + 1
        notes.append(
            f"{header['status'].capitalize()} · {interval(first, plan['through'])} unavailable"
        )
    if plan.get("sources") and isinstance(plan["sources"][-1], dict):
        end = plan["sources"][-1]["through"]
        if end > plan["through"]:
            notes.append(f"Outside recorded window · {interval(plan['through'] + 1, end)}")
    if plan.get("level") == "births":
        notes.append("Births only · dependency links not recorded")
    return notes


def neighborhood(path, head, tick, index, limit=12):
    """Resolve direct incoming and outgoing references in one verified snapshot."""
    integer(limit, 1, 64)
    with segments.verified(path, head, tick) as (header, rows):
        events = header["segment"]["events"]
        integer(index, 0, len(events) - 1)
        event = events[index]
        focus = node(tick, index, event)
        eid = event["id"]
        refs, fixed, initial = links(event)
        require(eid not in refs, "Event cannot be its own input")
        parents = {}
        children = []
        extra = 0
        seen = False
        boundary = set()
        for layer in rows:
            t = layer["tick"]
            boundary.update(
                w["producer"] for w in layer.get("boundary", []) if w["producer"] in refs
            )
            for i, other in enumerate(layer["events"]):
                key = other["id"]
                if key == eid:
                    require((t, i) == (tick, index) and not seen, "Duplicate focus identity")
                    seen = True
                elif key in refs:
                    require(not seen and key not in parents, "Invalid producer order")
                    parents[key] = node(t, i, other)
                elif seen:
                    relation = links(other)[0].get(eid)
                    if relation:
                        if len(children) < limit:
                            children.append(dict(node(t, i, other), links=relation))
                        else:
                            extra += 1
        incoming = []
        for key, relation in list(refs.items())[:limit]:
            entry = parents.get(key) or {
                "id": key,
                "marker": "Checkpoint input" if key in boundary else "Unresolved input",
            }
            incoming.append(dict(entry, links=relation))
        notes = gaps(header)
        missing = len(refs.keys() - parents.keys() - boundary)
        if missing:
            notes.append(f"Unresolved inputs · {missing}")
        if len(refs) > limit:
            notes.append(f"Display limit · {len(refs) - limit} more inputs")
        if extra:
            notes.append(f"Display limit · {extra} more consumers")
        if fixed:
            notes.append(f"{fixed} fixed-zero reads")
        if initial:
            notes.append(f"{initial} initial-state reads")
        if "reads" not in event and header["plan"].get("level") != "births":
            notes.append("Input links not recorded")
        return {
            "focus": focus,
            "event": event,
            "inputs": incoming,
            "outputs": children,
            "notes": notes,
        }
