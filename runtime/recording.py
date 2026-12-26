"""Publish bounded, checkpoint-indexed causal segments after native CPU replay."""

from collections import defaultdict
from itertools import chain

from . import competition, lineage, provenance, segments
from .plan import digest, file_id, integer, require


def updates(graph, start, through, level, keep):
    growth = graph.kind == "hg"
    ids = lineage.correspondence(graph.events) if growth else {}
    groups = defaultdict(list)
    for e in graph.events:
        groups[e["key"][0]].append(e)

    def birth(entity):
        return ids[entity] if growth else entity

    def output(w, producer):
        value = dict(w, producer=producer)
        if growth:
            value["birth_id"] = birth(w["entity"])
        return value

    paired = None
    if keep is not None:
        require(start < through, "priority experiment needs a later batch")
        frames = {
            t: [ids[w["entity"]] for e in groups[t] for w in e["writes"]]
            for t in range(start, through + 1)
        }
        paired = lineage.experiment(graph.origin["seed"], frames, keep, None)

    for t in range(start, through + 1):
        events = []
        for e in groups[t]:
            _, op, _ = e["key"]
            if t == start and op not in ("init", "set_cell"):
                continue
            born = [birth(w["entity"]) for w in e["writes"] if w.get("created")]
            dead = [birth(v) for v in e["destroyed"]]
            if level == "births" and not (born or dead):
                continue
            row = {
                "key": e["key"],
                "id": e["id"],
                "rule": op + ".v1",
                "births": born,
                "deaths": dead,
            }
            if level == "window":
                inputs = [
                    output(graph.output(r), graph.events[r[0]]["id"]) if r is not None else None
                    for r in e["reads"]
                ]
                old = {w["site"]: w for w in inputs if w}
                row.update(
                    reads=inputs,
                    writes=[
                        {"before": old.get(w["site"]), "after": output(w, e["id"])}
                        for w in e["writes"]
                    ],
                    draws=[],
                    rivals=[],
                )
            events.append(row)
        layer = {"events": events}
        if t == start and start > 0 and level == "window":
            # A fork journal at this clock applies after the pre-edit boundary.
            layer["boundary"] = [
                output(w, e["id"])
                for e in groups[t]
                if e["key"][1] != "set_cell"
                for w in e["writes"]
            ]
        if paired and t > start:
            k = t - start - 1
            layer["priority_experiment"] = {
                arm: paired[arm][k] for arm in ("control", "sham", "suppression")
            }
            layer["priority_experiment"]["journal"] = paired["journal"] if k == 0 else []
            priorities = {
                c["birth_id"]: c["priority"]
                for arm in ("control", "suppression")
                for c in paired[arm][k]["candidates"]
            }
            for event in events:
                event["draws"] = [
                    {
                        "scope": "priority_experiment",
                        "domain": lineage.DOMAIN,
                        "key": key,
                        "index": 0,
                        "word": priorities[key],
                    }
                    for key in event["births"]
                    if key in priorities
                ]
        yield t, layer


def execute(args):
    if args.action == "events":
        report = segments.load(args.recording, args.at, args.expect)
        return competition.explain(report, args.pair) if args.pair else report
    require(len(args.parent) <= 8, "at most eight parents")
    binary = args.bin / "biosphere-trace"
    graph = provenance.build(binary, args.campaign, args.run, args.parent)
    source = graph.sources[-1]
    campaign = args.campaign.resolve()
    summary = provenance.read(campaign / "reports/summary.json")
    attempt = provenance.one(a for a in summary["attempts"] if a["attempt_id"] == source["attempt"])
    require(
        attempt["path"] == f"runs/{source['run']}/attempts/{attempt['ordinal']}",
        "wrong recording attempt",
    )
    folder = campaign / attempt["path"]
    require(
        folder.resolve() == folder and folder.is_relative_to(campaign), "invalid attempt directory"
    )
    out = folder / "output"
    evidence = provenance.read(out / "evidence.json")
    require(file_id(out / "evidence.json") == source["evidence"], "attempt changed")
    h1 = graph.kind == "hg" and evidence["rule"] == "swap_middle"
    h2 = graph.kind == "hg" and not h1
    require(not h2 or source.get("lineage") == "complete", "requires complete H2 lineage")
    require(
        args.level == "window" or graph.kind == "life" or h2, "no birth recorder for this profile"
    )
    require(args.suppress is None or h1, "suppression requires ordered swaps")
    require(
        args.keep is None or (h2 and args.level == "window"),
        "priority experiment requires H2 window",
    )
    start = source["start"] if args.start is None else args.start
    require(start in evidence["checkpoints"], "start must be a retained checkpoint")
    end = source["start"] + len(evidence["decisions"]) if h1 else source["through"]
    through = integer(end if args.through is None else args.through, start, end)
    checkpoints = {}
    for t in evidence["checkpoints"]:
        if start <= t <= through:
            marker = out / f"{t}.manifest.json"
            sha = evidence["sha256"][str(t)]
            require(
                provenance.read(marker)["sha256"] == sha == file_id(out / f"{t}.{graph.kind}"),
                "checkpoint mismatch",
            )
            checkpoints[str(t)] = sha
    plan = {
        "format": segments.FORMAT,
        "engine": graph.kind,
        "origin": graph.origin,
        "sources": graph.sources,
        "recorder": file_id(binary),
        "start": start,
        "through": through,
        "level": args.level,
        "checkpoints": checkpoints,
        "suppress": args.suppress,
        "keep": args.keep,
    }
    if h1:
        layers = competition.layers(graph, folder, binary, start, through, args.suppress)
    else:
        layers = updates(graph, start, through, args.level, args.keep)
    # Validate the selected edit and native replays before creating a recording.
    first = next(layers, None)
    require(first is not None and first[0] == start, "missing recording boundary")
    layers = chain([first], layers)
    path = folder / "events"
    path.mkdir(exist_ok=True)
    return segments.persist(path / (digest(plan) + ".sqlite"), plan, layers, args.budget_bytes)
