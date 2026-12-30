"""MET08. Open agent boundaries and ecological accounting over verified histories."""

import json
import math
from copy import deepcopy
from fractions import Fraction

from runtime.plan import digest, name, read, require, unique

from . import agents, genomes


def settle(opening, state, frame, spec):
    """Stage external entries, pair fusions and live transfers after ordinary settlement."""
    require(
        isinstance(spec, dict) and spec.keys() <= {"eligible", "arrivals", "mergers", "transfers"},
        "invalid ecology boundary",
    )
    before = agents.roster(opening["agents"])
    tick = state["tick"]
    units = state["resource"] == "integer"
    current = agents.roster(state["agents"])
    live = current.keys() & before.keys()
    retired = set(state["retired"])
    rows = {"arrivals": [], "mergers": [], "transfers": []}
    if "eligible" in spec:
        eligible = agents.sequence(spec["eligible"], 256)
        attempted = {x["parent"] for x in frame["births"] + frame["rejected"]}
        require(
            all(name(k) in before for k in eligible)
            and len(set(eligible)) == len(eligible)
            and attempted <= set(eligible),
            "invalid reproductive opportunities",
        )
        rows["eligible"] = sorted(eligible)

    for pair in agents.sequence(spec.get("mergers", []), 128):
        require(
            isinstance(pair, list)
            and len(pair) == 2
            and all(name(k) in live for k in pair)
            and pair[0] != pair[1],
            "invalid merger",
        )
        left, right = [current.pop(k) for k in pair]
        live.difference_update(pair)
        retired.update(pair)
        require(
            all(a.get("genome", {}).get("kind") == "sequence" for a in (left, right)),
            "merger requires two sequences",
        )
        total = sum(agents.amount(a["store"], units) for a in (left, right))
        key = digest(["agents.merge.v1", tick, pair])
        require(key not in retired and key not in current, "merger collision")
        current[key] = {
            "id": key,
            "population": left["population"],
            "store": agents.external(total, units),
            "genome": {
                "kind": "sequence",
                "data": left["genome"]["data"] + right["genome"]["data"],
            },
        }
        rows["mergers"].append({"id": key, "sources": list(pair), "store": current[key]["store"]})

    received = set()
    for edit in agents.sequence(spec.get("transfers", []), 256):
        require(
            isinstance(edit, dict)
            and edit.keys() == {"donor", "recipient", "at", "start", "length"},
            "invalid live transfer",
        )
        donor = name(edit["donor"])
        dest = name(edit["recipient"])
        require(
            donor in live and dest in live and donor != dest and dest not in received,
            "invalid live endpoints",
        )
        received.add(dest)
        g = deepcopy(current[dest].get("genome"))
        require(g and g["kind"] == "sequence", "transfer requires sequence")
        op = dict(edit, id="live", op="transfer", chance=[1, 1])
        del op["recipient"]
        genomes.validate_edit(g, op, before)
        genomes.apply(g, op, before)
        genomes.decode(g)
        current[dest] = dict(current[dest], genome=g)
        rows["transfers"].append(
            dict(edit, source=digest(before[donor]["genome"]), result=digest(g))
        )

    incoming = []
    for entry in agents.sequence(spec.get("arrivals", []), 256):
        require(
            isinstance(entry, dict)
            and entry.keys() == {"source", "event", "agent"}
            and isinstance(entry["agent"], dict)
            and "id" not in entry["agent"],
            "invalid immigrant",
        )
        source, event = name(entry["source"]), name(entry["event"])
        key = digest(["agents.arrival.v1", tick, source, event])
        require(key not in current and key not in retired, "duplicate immigrant")
        agent = dict(entry["agent"], id=key)
        agents.roster([agent])
        incoming.append(agents.amount(agent["store"], units))
        current[key] = agent
        rows["arrivals"].append(
            {
                "id": key,
                "source": source,
                "event": event,
                "population": agent["population"],
                "store": agent["store"],
                "specimen": digest(agent),
            }
        )
    for field in ("arrivals", "mergers", "transfers"):
        rows[field].sort(key=lambda x: x.get("id", x.get("recipient")))
    rows["cancelled"] = sorted(m["id"] for m in state["queue"] if m["to"] in retired)
    updated = dict(
        state,
        agents=[current[k] for k in sorted(current)],
        retired=sorted(retired),
        queue=[m for m in state["queue"] if m["to"] not in retired],
    )
    agents.validate(updated)
    denominator = 1
    for value in [*updated["stocks"].values(), *(a["store"] for a in updated["agents"])]:
        denominator = math.lcm(denominator, agents.amount(value, units).denominator)
        require(denominator.bit_length() <= 1024, "agent precision budget exceeded")

    def inventory(world):
        return sum(agents.amount(x, units) for x in world["stocks"].values()) + sum(
            agents.amount(a["store"], units) for a in world["agents"]
        )

    initial, final = inventory(opening), inventory(updated)
    require(initial + sum(incoming) == final, "ecology inventory mismatch")
    rows["inventory"] = {
        "opening": str(initial),
        "input": str(sum(incoming)),
        "closing": str(final),
        "residual": "0",
    }
    return updated, dict(frame, ecology=rows, after=digest(updated))


def rebuild_boundary(nodes, live, rows, tick, node):
    for event in rows["mergers"]:
        pair = event["sources"]
        key = event["id"]
        require(
            len(set(pair)) == len(pair) == 2
            and set(pair) <= live
            and key not in nodes
            and key == digest(["agents.merge.v1", tick, pair]),
            "invalid merger history",
        )
        nodes[key] = dict(node(nodes[pair[0]]["population"], tick, []), merged_from=pair)
        live.difference_update(pair)
        for source in pair:
            nodes[source].update(merged=tick, successor=key)
    for transfer in rows["transfers"]:
        require(
            {transfer["donor"], transfer["recipient"]} <= live
            and transfer["donor"] != transfer["recipient"],
            "invalid live transfer",
        )
    for event in rows["arrivals"]:
        key = event["id"]
        require(
            key not in nodes
            and key == digest(["agents.arrival.v1", tick, event["source"], event["event"]]),
            "invalid arrival history",
        )
        nodes[key] = dict(node(event["population"], tick, []), immigrant=event["source"])
        live.add(key)
    live.update(m["id"] for m in rows["mergers"])


def ratio(n, d):
    return str(Fraction(n, d)) if d else None


def audit(report, sample=None):
    from .population import verify

    verify(report)
    nodes = report["summary"]["individuals"]
    observed = (
        set(sorted(nodes, key=lambda k: digest(["ecology.sample.v1", k]))[::2])
        if sample is None
        else set(sample)
    )
    require(sample is None or len(observed) == len(sample), "duplicate sample ID")
    require(observed <= nodes.keys(), "unknown ancestry sample")
    links = [(p, k) for k, n in nodes.items() for p in n["parents"] + n.get("merged_from", [])]

    def coverage(ids):
        seen = sum(a in ids and b in ids for a, b in links)
        return {"members": len(ids), "links": seen, "fraction": ratio(seen, len(links))}

    # Every founder and immigrant starts a distinct lineage. Recombination
    # and mergers propagate both sources, never the transfer donor alone.
    roots = {k: 1 << i for i, k in enumerate(sorted(report["founders"]))}
    live = set(roots)
    prior = (1 << len(roots)) - 1
    totals = {
        "births": 0,
        "immigration": 0,
        "mergers": 0,
        "deaths": 0,
        "live_transfers": 0,
        "birth_transfers": 0,
        "rejected": 0,
    }
    opportunities = observed_births = 0
    unknown = []
    timeline = []
    resource_ticks = {f["tick"] - 1 for f in report["frames"] if "selection" in f}
    for frame in report["frames"]:
        rows = frame.get("ecology", {})
        arrivals = rows.get("arrivals", [])
        mergers = rows.get("mergers", [])
        births = frame["births"]
        opening = len(live)
        for b in births:
            key = b["child"]
            roots[key] = 0
            for parent in b["parents"]:
                roots[key] |= roots[parent]
            live.add(key)
        for death in frame["deaths"]:
            live.remove(death["agent"])
        for m in mergers:
            a, b = m["sources"]
            roots[m["id"]] = roots[a] | roots[b]
            live.difference_update((a, b))
            live.add(m["id"])
        for arrival in arrivals:
            roots[arrival["id"]] = 1 << len(roots)
            live.add(arrival["id"])
        now = 0
        for key in live:
            now |= roots[key]
        counts = {
            "births": len(births),
            "immigration": len(arrivals),
            "mergers": len(mergers),
            "deaths": len(frame["deaths"]),
            "live_transfers": len(rows.get("transfers", [])),
            "birth_transfers": sum(len(b["transfers"]) for b in births),
            "rejected": len(frame["rejected"]),
        }
        for k, v in counts.items():
            totals[k] += v
        require(
            len(live)
            == opening + len(births) + len(arrivals) - len(mergers) - len(frame["deaths"])
            == report["summary"]["census"][frame["tick"]],
            "ecological census mismatch",
        )
        eligible = (
            len(rows["eligible"])
            if "eligible" in rows
            else frame.get("selection", {}).get("eligible")
        )
        if frame["tick"] in resource_ticks:
            eligible = 0
        if eligible is None:
            unknown.append(frame["tick"])
        else:
            opportunities += eligible
            observed_births += len(births)
        timeline.append(
            dict(
                counts,
                tick=frame["tick"],
                opening=opening,
                closing=len(live),
                eligible=eligible,
                lost=(prior & ~now).bit_count(),
                gained=(now & ~prior).bit_count(),
                turnover=ratio((now ^ prior).bit_count(), (now | prior).bit_count()),
            )
        )
        prior = now
    return {
        "schema": "biosphere.ecology.v1",
        "history_sha256": report["history_sha256"],
        "founders": len(report["founders"]),
        "closing": len(live),
        "totals": totals,
        "timeline": timeline,
        "reproduction": {
            "eligible": opportunities,
            "births": observed_births,
            "per_opportunity": ratio(observed_births, opportunities),
            "unmeasured_ticks": unknown,
        },
        "ancestry": {
            "full": coverage(set(nodes)),
            "sample": coverage(observed),
            "sample_ids": sorted(observed),
        },
    }


def run(source, sample):
    return audit(json.loads(read(source), object_pairs_hook=unique), sample)
