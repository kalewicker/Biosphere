"""Time-ordered agent pedigrees reconstructed from committed phase events."""

import json
from copy import deepcopy

from runtime.plan import MIB, digest, encode, name, read, require, unique

from . import agents, ecology, selection

SCHEMA = "biosphere.population.v1"


def _events(receipt):
    attempts = {a["parent"]: a for a in receipt.get("conceptions", [])}
    births = []
    for birth in sorted(receipt["births"], key=lambda b: b["child"]):
        attempt = attempts.get(birth["parent"])
        record = dict(birth, parents=[birth["parent"]], transfers=[])
        if attempt:
            inheritance = attempt["inheritance"]
            record["parents"] = [segment["parent"] for segment in inheritance["intervals"]]
            record["contributions"] = inheritance["intervals"]
            record["vertical"] = inheritance["vertical"]
            record["genome"] = attempt["variation"]["result"]
            for transfer in inheritance["transfers"]:
                # A later edit may remove some or all of the transferred segment.
                positions = [
                    [i, j]
                    for i, (kind, source, j) in enumerate(inheritance["loci"])
                    if kind == "transfer" and source == transfer["id"]
                ]
                record["transfers"].append(dict(transfer, retained=positions))
        births.append(record)
    rejected = [
        {"parent": k, "event": a["variation"]["child"], "reason": a["variation"]["rejected"]}
        for k, a in sorted(attempts.items())
        if "rejected" in a["variation"]
    ]
    return {
        "tick": receipt["tick"],
        "before": receipt["before"],
        "after": receipt["after"],
        "births": births,
        "deaths": sorted(receipt["deaths"], key=lambda d: d["agent"]),
        "rejected": rejected,
    }


def _node(population, tick, parents):
    return {
        "population": population,
        "created": tick,
        "died": None,
        "parents": parents,
        "children": [],
        "donations": [],
        "rejections": 0,
    }


def rebuild(founders, frames):
    """Compute the population census and branch lifetimes without consulting the final roster."""
    nodes = {name(k): _node(name(pop), 0, []) for k, pop in sorted(founders.items())}
    live = set(nodes)
    counts = [len(live)]
    for tick, frame in enumerate(frames, 1):
        require(
            frame["tick"] == tick and (tick == 1 or frame["before"] == frames[tick - 2]["after"]),
            "population history gap",
        )
        # Only the opening cohort may contribute. Death is settled after reproduction.
        attempted = set()
        for event in frame["rejected"]:
            parent = event["parent"]
            require(
                parent in live
                and parent not in attempted
                and event["event"] == digest(["agents.birth.v1", parent, tick]),
                "invalid rejected conception",
            )
            attempted.add(parent)
            nodes[parent]["rejections"] += 1
        born = set()
        for event in frame["births"]:
            parents = event["parents"]
            child = event["child"]
            key = event["parent"]
            require(
                1 <= len(parents) <= 2
                and key == parents[0]
                and len(set(parents)) == len(parents)
                and set(parents) <= live
                and key not in attempted
                and child not in nodes
                and child == digest(["agents.birth.v1", key, tick]),
                "invalid descent",
            )
            attempted.add(key)
            born.add(child)
            nodes[child] = _node(nodes[key]["population"], tick, parents)
            for parent in parents:
                nodes[parent]["children"].append(child)
            for transfer in event["transfers"]:
                donor = transfer["donor"]
                require(donor in live, "invalid transfer source")
                nodes[donor]["donations"].append(
                    {
                        "tick": tick,
                        "child": child,
                        "edit": transfer["id"],
                        "retained": len(transfer["retained"]),
                    }
                )
        for death in frame["deaths"]:
            key = death["agent"]
            require(key in live, "death outside lifetime")
            nodes[key]["died"] = tick
            live.remove(key)
        if "ecology" in frame:
            ecology.rebuild_boundary(nodes, live, frame["ecology"], tick, _node)
        live.update(born)
        counts.append(len(live))

    # Propagate sets of terminal survivors backwards. Bitwise union counts a
    # descendant once even if two branches meet again in a subsequent mating.
    bits = {k: 1 << i for i, k in enumerate(sorted(live))}
    descent = bits.copy()
    for key in reversed(nodes):
        node = nodes[key]
        mask = bits.get(key, 0)
        last = node["died"] or node.get("merged", 0)
        successors = node["children"] + ([node["successor"]] if "successor" in node else [])
        for child in successors:
            mask |= bits[child]
            last = max(last, nodes[child]["extinct"] or 0)
        bits[key] = mask
        direct = descent.get(key, 0)
        for child in node["children"]:
            direct |= descent[child]
        descent[key] = direct
        node["living_descendants"] = direct.bit_count() - int(key in live)
        if mask != direct:
            node["additional_fusion_successors"] = (mask & ~direct).bit_count()
        node["extinct"] = None if mask else last
    return {
        "individuals": nodes,
        "census": counts,
        "survivors": sorted(live),
        "extinct_founders": sorted(k for k in founders if nodes[k]["extinct"] is not None),
    }


def _steps(state, step):
    if isinstance(step, dict) and "ecology" in step:
        require(step.keys() == {"phase", "ecology"}, "invalid ecology step")
        settled, receipt = agents.advance(state, step["phase"])
        updated, frame = ecology.settle(state, settled, _events(receipt), step["ecology"])
        return updated, [frame]
    if isinstance(step, dict) and "selection" in step:
        require(
            step.keys() == {"phase", "selection", "arm"}
            and step["arm"] in ("ecological", "explicit", "null"),
            "invalid selection branch",
        )
        panel = selection.compare(state, step["phase"], step["selection"])
        arm = panel["arms"][step["arm"]]
        first = _events(panel["resource_phase"])
        second = _events(arm["receipt"])
        second["selection"] = {
            "arm": step["arm"],
            "selected": arm["selected"],
            "eligible": panel["eligible"],
            "attempts": arm["attempts"],
        }
        return agents.restore(arm["checkpoint"]), [first, second]
    state, receipt = agents.advance(state, step)
    return state, [_events(receipt)]


def history(initial, steps):
    """Start a complete history at the founder boundary."""
    return _extend(initial, agents.initial(initial), [], [], steps)


def resume(prior, expected, steps):
    """Replay a pinned prefix before continuing from its terminal agent checkpoint."""
    require(isinstance(expected, str), "expected population history digest")
    verify(prior, expected)
    return _extend(
        prior["initial"],
        agents.restore(prior["checkpoint"]),
        deepcopy(prior["frames"]),
        prior["steps"],
        steps,
    )


def _extend(initial, state, frames, prefix, steps):
    founders = {a["id"]: a["population"] for a in initial["agents"]}
    size = sum(len(encode(frame)) for frame in frames)
    require(
        isinstance(steps, list) and len(prefix) + len(steps) <= 4096, "invalid population steps"
    )
    for step in steps:
        state, new = _steps(state, step)
        size += sum(len(encode(frame)) for frame in new)
        require(size <= 2 * MIB and len(frames) + len(new) <= 4096, "population event limit")
        frames.extend(new)
    summary = rebuild(founders, frames)
    require(
        summary["survivors"] == sorted(agents.roster(state["agents"]))
        and sorted(
            k for k, n in summary["individuals"].items() if n["died"] is not None or "merged" in n
        )
        == state["retired"],
        "population reconstruction mismatch",
    )
    report = {
        "schema": SCHEMA,
        "initial": deepcopy(initial),
        "steps": deepcopy(prefix + steps),
        "founders": founders,
        "frames": frames,
        "summary": summary,
        "checkpoint": agents.snapshot(state),
    }
    return dict(report, history_sha256=digest(report))


def verify(report, expected=None):
    require(
        isinstance(report, dict)
        and report.get("schema") == SCHEMA
        and (expected is None or report.get("history_sha256") == expected),
        "unexpected population history",
    )
    require(
        encode(history(report["initial"], report["steps"])) == encode(report),
        "population replay mismatch",
    )


def run(source, previous=None):
    doc = json.loads(read(source), object_pairs_hook=unique)
    require(
        isinstance(doc, dict) and isinstance(doc.get("steps"), list), "expected population steps"
    )
    if previous is None:
        require(doc.keys() == {"initial", "steps"}, "expected population founders")
        result = history(doc["initial"], doc["steps"])
    else:
        require(
            doc.keys() == {"previous_sha256", "steps"} and isinstance(doc["previous_sha256"], str),
            "expected population history digest",
        )
        prior = json.loads(read(previous), object_pairs_hook=unique)
        result = resume(prior, doc["previous_sha256"], doc["steps"])
    require(len(json.dumps(result, indent=2)) + 1 <= 4 * MIB, "population report exceeds 4 MiB")
    return result
