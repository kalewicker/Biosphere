"""EVO08. Two-generation transfer assay for a directed metabolic ring."""

import json

from runtime.plan import digest, encode, integer, name, read, require, unique

from . import agents, population


def validate(spec):
    require(
        isinstance(spec, dict)
        and spec.keys() == {"members", "ring", "shuffle", "isolate", "pool", "merge", "grant"},
        "invalid collective assay",
    )
    members = spec["members"]
    require(isinstance(members, dict) and 3 <= len(members) <= 16, "expected 3 to 16 members")
    for key, role in members.items():
        name(key)
        require(
            isinstance(role, str) and len(role) == 1 and role.isascii() and role.isalpha(),
            "invalid role",
        )
    require(len(set(members.values())) == len(members), "ambiguous role")
    for field in ("ring", "shuffle"):
        order = spec[field]
        require(
            isinstance(order, list)
            and len(order) == len(members)
            and all(name(k) in members for k in order)
            and set(order) == members.keys(),
            "invalid component permutation",
        )
    require(spec["ring"] != spec["shuffle"], "unchanged shuffle")
    require(name(spec["isolate"]) in members, "unknown isolate")
    pair = spec["merge"]
    require(
        isinstance(pair, list)
        and len(pair) == 2
        and all(name(k) in members for k in pair)
        and pair[0] != pair[1],
        "invalid fusion pair",
    )
    integer(spec["pool"], 0, 2 * len(members))
    integer(spec["grant"], 1, 3)


def world(rows, pool):
    return {
        "agents": rows,
        "stocks": {"pool": pool},
        "capacity": 4,
        "activation": "synchronous",
        "resource": "integer",
    }


def edge(kind, source, start, target, end):
    require(start < end, "noncausal collective edge")
    return {"kind": kind, "source": source, "start": start, "target": target, "end": end}


def assay(spec, source, arm):
    home = agents.roster(source["agents"])
    ring = spec["ring"]
    order = ring
    if arm in ("isolate", "rescue"):
        order = [spec["isolate"]]
    elif arm == "shuffle":
        order = spec["shuffle"]
    destination = "home" if arm in ("baseline", "sham") else "recipient"
    if arm == "sham":
        source = agents.restore(json.loads(encode(agents.snapshot(source))))
        home = agents.roster(source["agents"])
    initial = world([dict(home[k], population=destination) for k in sorted(order)], spec["pool"])
    state = agents.initial(initial)
    expected = [home[k]["genome"]["data"] for k in ring]
    needed = {role: expected[i - 1] for i, role in enumerate(expected)}
    steps = []
    observations = []
    edges = []
    groups = []
    previous = None

    def advance(actions):
        nonlocal state
        phase = {"actions": actions}
        steps.append(phase)
        state, receipt = agents.advance(state, phase)
        return receipt

    for generation in range(2):
        tick = state["tick"]
        roster = agents.roster(state["agents"])
        roles = [roster[k]["genome"]["data"] for k in order]
        group = "group/" + digest(["collective.v1", tick, order]) if order else None
        organized = len(order) == len(ring) and all(
            needed[r] == roles[i - 1] for i, r in enumerate(roles)
        )
        # A contact control loses its links when offspring disperse.
        linked = len(order) > 1 and not (arm == "contact" and generation)
        messages = [
            {
                "agent": k,
                "send": [{"to": order[(i + 1) % len(order)], "delay": 1, "value": ord(roles[i])}],
            }
            for i, k in enumerate(order)
        ]
        if not linked:
            messages = []
        if arm == "rescue" and order:
            # Inject the missing cue through the same delayed inbox, without a partner.
            messages = [
                {
                    "agent": order[0],
                    "send": [{"to": order[0], "delay": 1, "value": ord(needed[roles[0]])}],
                }
            ]
        sent = advance(messages)
        settled = advance(
            [
                {
                    "agent": k,
                    "requests": [
                        {
                            "id": digest([tick, k]),
                            "source": "pool",
                            "amount": 1,
                            "signal": ord(needed[r]),
                        }
                    ],
                }
                for k, r in zip(order, roles, strict=True)
            ]
        )
        funded = {t["agent"] for t in settled["transfers"] if t["accepted"] == 1}
        for grant in settled["transfers"]:
            if grant["accepted"]:
                edges.append(edge("transfer", "stock/pool", tick + 1, grant["agent"], tick + 2))
        viable = bool(order) and len(funded) == len(order)
        births = advance(
            [
                {"agent": k, "birth": 1} if k in funded else {"agent": k, "death": "pool"}
                for k in order
            ]
        )["births"]
        children = {b["parent"]: b["child"] for b in births}
        for parent, child in children.items():
            edges.append(edge("descent", parent, tick + 2, child, tick + 3))
        groups.append(
            {
                "id": group,
                "tick": tick,
                "members": order,
                "roles": roles,
                "linked": linked,
                "organized": organized and linked,
                "viable": viable,
                "funded": sorted(funded),
                "children": children,
            }
        )
        observations.append(
            {
                "sent": sent["sent"],
                "received": settled["inbox"],
                "claims": settled["transfers"],
                "suppressed": settled["suppressed"],
                "remaining": state["stocks"]["pool"],
            }
        )
        if previous and previous["organized"] and organized and linked and viable:
            edges.append(edge("fission", previous["id"], previous["tick"], group, tick + 2))
            for k in order:
                edges.append(edge("contribution", k, tick, group, tick + 2))
        previous = groups[-1]
        order = [children[k] for k in order if k in children]
    history = population.history(initial, steps)
    require(history["checkpoint"] == agents.snapshot(state), "assay settlement mismatch")
    return {
        "history": history,
        "groups": groups,
        "observer": observations,
        "edges": edges,
        "outcome": {
            "viable": groups[0]["viable"],
            "component_births": len(groups[0]["children"]),
            "organized_descendants": sum(e["kind"] == "fission" for e in edges),
        },
    }


def fusion(spec, source, omit=None, retire=False):
    pair = spec["merge"]
    roster = agents.roster(source["agents"])
    initial = world(
        [dict(roster[k], store=0 if k == omit else roster[k]["store"]) for k in pair], 0
    )
    first = {"phase": {"actions": []}, "ecology": {"mergers": [pair]}}
    merge = population.history(initial, [first])["frames"][0]["ecology"]["mergers"][0]
    key = merge["id"]
    actions = []
    if not retire and merge["store"] >= spec["grant"]:
        actions = [{"agent": key, "birth": spec["grant"]}]
    hold = [{"agent": key, "death": "pool"}] if retire else []
    history = population.history(initial, [first, {"actions": hold}, {"actions": actions}])
    live = agents.roster(history["checkpoint"]["state"]["agents"])
    edges = [edge("fusion", k, 0, key, 1) for k in pair]
    transmitted = []
    for b in history["frames"][-1]["births"]:
        child = b["child"]
        edges.append(edge("descent", key, 2, child, 3))
        data = live[child]["genome"]["data"]
        transmitted = [k for i, k in enumerate(pair) if data[i] == roster[k]["genome"]["data"]]
    return {
        "history": history,
        "edges": edges,
        "founders": pair,
        "pooled": merge["store"],
        "durable": key in live,
        "transmitted": transmitted,
    }


def evaluate(spec):
    validate(spec)
    source = agents.initial(
        world(
            [
                {
                    "id": k,
                    "population": "home",
                    "store": 1,
                    "genome": {"kind": "sequence", "data": r},
                }
                for k, r in sorted(spec["members"].items())
            ],
            spec["pool"],
        )
    )
    arms = {
        arm: assay(spec, source, arm)
        for arm in ("baseline", "sham", "isolate", "rescue", "whole", "shuffle", "contact")
    }
    require(encode(arms["baseline"]) == encode(arms["sham"]), "sham mismatch")
    merged = fusion(spec, source)
    withdrawal = {k: fusion(spec, source, omit=k) for k in spec["merge"]}
    dependent = [k for k, v in withdrawal.items() if merged["transmitted"] and not v["transmitted"]]
    return {
        "schema": "collective.v1",
        "spec": spec,
        "candidate": agents.snapshot(source),
        "arms": arms,
        "comparison": {k: v["outcome"] for k, v in arms.items()},
        "merger": {
            "intact": merged,
            "retired": fusion(spec, source, retire=True),
            "withdrawal": withdrawal,
            "required_stores": dependent,
        },
    }


def run(source, verify):
    doc = json.loads(read(source), object_pairs_hook=unique)
    if verify:
        require(
            isinstance(doc, dict) and encode(evaluate(doc.get("spec"))) == encode(doc),
            "collective replay mismatch",
        )
        return {"verified": True, "sha256": digest(doc)}
    return evaluate(doc)
