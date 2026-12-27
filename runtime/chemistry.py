"""Spatial chemistry measurement, replay, and paired locality panel."""

import sys
from collections import Counter
from pathlib import Path
from statistics import fmean

from engines.chemistry import world
from science.measurements.construction import measure

from . import segments
from .autopsy import WINDOWS, plateau
from .complexity import Depth
from .plan import digest, encode, require

SEEDS = tuple(range(901, 907))


def plan(p):
    p = world.parameters(**p)
    _, first = next(world.layers(p))
    origin = {"model": {"name": "spatial_chains.v1", "parameters": p}}
    return {
        "format": segments.FORMAT,
        "engine": "chemistry",
        "level": "window",
        "origin": origin,
        "start": 0,
        "through": p["steps"],
        "sources": [digest(origin)],
        "checkpoints": {"0": digest(first)},
    }


def check_detector(frames, ledger, result, survival):
    """Check track-based confirmations against uninterrupted molecule identities."""
    births = {}
    previous = {}
    confirmed = {}
    for (tick, nodes), volume in zip(frames, ledger, strict=True):
        require(
            len(nodes) == volume["chains"]
            and sum(len(n["type"]) for n in nodes) == volume["atoms"],
            "incomplete molecule census",
        )
        eligible = {}
        for node in nodes:
            entity = node["entity"]
            if entity not in births:
                levels = {
                    previous[k]: confirmed[previous[k]][1]
                    for k in node["parts"]
                    if previous[k] in confirmed
                }
                top = max(levels.values(), default=0)
                births[entity] = (tick, top + int(list(levels.values()).count(top) > 1))
            born, level = births[entity]
            if tick == born + survival:
                kind = node["type"]
                eligible[kind] = min(level, eligible.get(kind, level))
        for kind, level in eligible.items():
            confirmed.setdefault(kind, (tick, level))
        previous = {n["id"]: n["type"] for n in nodes}
    measured = {
        kind: (r["confirmation"]["tick"], r["confirmation"]["level"])
        for kind, r in result["types"].items()
        if r["confirmation"]
    }
    require(confirmed == measured, "chain confirmation mismatch")
    return {"chains": len(births), "confirmed_types": len(confirmed), "ticks": len(frames)}


def analyze(config, rows=None, survival=2):
    p = config["origin"]["model"]["parameters"]
    require(config == plan(p), "invalid chemistry plan")
    causal = Depth()
    previous = {}
    frames = []
    ledger = []
    counts = Counter()
    head = digest(config)
    for tick, layer in world.layers(p):
        segment = {
            **layer,
            "tick": tick,
            "checkpoint": config["checkpoints"].get(str(tick)),
            "previous": head,
        }
        head = digest(segment)
        if rows is not None:
            saved = next(rows, None)
            require(saved is not None and digest(saved) == head, "chemistry replay mismatch")
        events = layer["events"]
        causal.add(tick, events, [])
        counts.update(e["key"][1] for e in events)
        current = {}
        nodes = []
        for e in events:
            if e["key"][1] == "shuffle":
                continue
            for w in e["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                parents = e["deaths"] if entity in e["births"] else [entity]
                links = [previous[k] for k in parents]
                ident = f"chain/{tick}/{cell['site']}"
                current[entity] = ident
                nodes.append(
                    {
                        "id": ident,
                        "type": "".join(a[0] for a in cell["atoms"]),
                        "entity": entity,
                        "site": cell["site"],
                        "links": links,
                        "parts": links if e["key"][1] == "bond" else [],
                        "causal_depth": causal.depth[e["id"]],
                    }
                )
        frames.append((tick, nodes))
        ledger.append(layer["ledger"])
        previous = current
    require(rows is None or next(rows, None) is None, "unexpected chemistry suffix")
    result = measure(frames, survival)
    return {
        **result,
        "census_check": check_detector(frames, ledger, result, survival),
        "causal_depth": causal.result(),
        "ledger": ledger,
        "operations": dict(counts),
        "detector": "chemistry.oriented_chain.v1",
        "observations": [n for _, nodes in frames for n in nodes],
        "replay_head": head,
    }


def single(p, path=None):
    config = plan(p)
    if path:
        if path.exists():
            require(segments.load(path)["plan"] == config, "event source changed")
        saved = segments.persist(path, config, world.layers(p), segments.MAX_BYTES)
        require(saved["status"] == "complete", "incomplete chemistry recording")
        with segments.verified(path, saved["head"]) as (_, rows):
            result = analyze(config, rows)
        require(result["replay_head"] == saved["head"], "inconsistent archive")
    else:
        result = analyze(config)
    confirmed = [v["confirmation"] for v in result["types"].values() if v["confirmation"]]
    levels = [
        max((c["level"] for c in confirmed if c["tick"] <= t), default=None)
        for t in WINDOWS
        if t <= p["steps"]
    ]
    return {
        "parameters": p,
        "census_check": result["census_check"],
        "head": result["replay_head"],
        "initial": config["checkpoints"]["0"],
        "operations": result["operations"],
        "ledger": result["ledger"],
        "levels": levels,
        "reuse_depth": result["reuse_depth"],
        "persistent_novelty": result["persistent_novelty"],
        "computational_depth": result["causal_depth"]["maximum"],
    }


def panel():
    pairs = []
    for seed in SEEDS:
        local, shuffled = (
            single(world.parameters(seed, 8, 36, 48, mode)) for mode in (False, True)
        )
        require(local["initial"] == shuffled["initial"], "unmatched initial conditions")
        diff = {
            "depth": local["reuse_depth"]["maximum"] - shuffled["reuse_depth"]["maximum"],
            "novelty": local["persistent_novelty"] - shuffled["persistent_novelty"],
            "bonds": local["ledger"][-1]["bonds"] - shuffled["ledger"][-1]["bonds"],
        }
        pairs.append({"seed": seed, "local": local, "shuffled": shuffled, "difference": diff})
    gates = {
        arm: plateau(
            [
                {
                    "stop": "horizon",
                    "instrument": r[arm]["census_check"]["ticks"] == 49,
                    "levels": r[arm]["levels"],
                }
                for r in pairs
            ]
        )
        for arm in ("local", "shuffled")
    }
    return {
        "pairs": pairs,
        "plateau": gates,
        "mean_local_minus_shuffled": {
            k: fmean(r["difference"][k] for r in pairs) for k in ("depth", "novelty", "bonds")
        },
    }


def report(data):
    result = {"format": "biosphere.chemistry.v1", "survival_intervals": 2, **data}
    result["digest"] = digest(result)
    return result


def execute(args):
    if args.export:
        require(not args.export.exists(), "export path exists")
        require(
            not args.record or args.record.resolve() != args.export.resolve(), "overlapping outputs"
        )
    if args.seed is None:
        require(
            not args.shuffled
            and not args.record
            and (args.side, args.stock, args.steps) == (8, 36, 48),
            "single-world parameters require --seed",
        )
        result = report(panel())
    else:
        p = world.parameters(args.seed, args.side, args.stock, args.steps, args.shuffled)
        result = report(single(p, args.record))
    if args.export:
        with args.export.open("x") as stream:
            stream.write(encode(result) + "\n")
        return {k: v for k, v in result.items() if k not in ("ledger", "pairs")}
    return result


if __name__ == "__main__":
    command, folder = sys.argv[1:]
    path = Path(folder) / "report.json"
    data = encode(report(panel())) + "\n"
    if command == "run":
        path.parent.mkdir()
        with path.open("x") as stream:
            stream.write(data)
    else:
        require(command == "verify" and path.read_text() == data, "chemistry panel replay mismatch")
