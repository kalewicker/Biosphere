"""Resolve typed roles and run one checkpoint interval in a child process."""

import json
import resource
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from .extensions import invoke, resolve
from .plan import MIB, digest, encode, file_id, integer, name, read, require, unique

FUNCTIONS = {
    "initializer": "initial",
    "observer": "observe",
    "intervention": "apply",
    "controller": "decide",
}


def descriptor(path, data):
    kind = data.get("kind")
    fields = {"api", "id", "version", "kind", "operation", "state_schema", "module", "backend"}
    require(
        kind in FUNCTIONS
        and data.get("backend") == "cpu"
        and set(data) == fields | ({"measurement_type"} if kind == "observer" else set()),
        "invalid role manifest",
    )
    for key in ("id", "version", "operation", "state_schema"):
        name(data[key])
    module = (path.parent / data["module"]).resolve(strict=True)
    require(module.is_file() and module.stat().st_size <= MIB, "invalid role module")
    info = {k: v for k, v in data.items() if k != "module"}
    info.update(
        sha256=file_id(module),
        capabilities=["integer_series" if kind == "observer" else FUNCTIONS[kind]],
    )
    if kind == "observer":
        require(info["measurement_type"] in ("int64", "uint64"), "invalid measurement type")
        info["measurement"] = {"name": info["operation"], "type": info["measurement_type"]}
    return info, info, module


def plan(binary, t, registry, selector):
    require(
        set(selector)
        <= {
            "engine",
            "initializer",
            "observers",
            "interventions",
            "schedule",
            "controller",
            "checkpoint_every",
        },
        "unexpected composition field",
    )
    providers = {}
    paths = {}
    info, spec, module = resolve(
        registry,
        "engine",
        selector["engine"],
        ["checkpoint"],
        apis=("biosphere.engine.v1", "biosphere.c.v1"),
    )
    native = info["api"] == "biosphere.c.v1"
    schema = info["state_schema"]
    recipe = json.loads(t["input"], object_pairs_hook=unique)
    require(isinstance(recipe, dict), "invalid recipe")
    if native:
        require(len(encode(recipe)) <= 16384, "oversized native config")
        stop = integer(recipe["steps"], 1, 24)
        period = integer(selector["checkpoint_every"], 1, stop)
        config = recipe
        size = 512
    else:
        require(
            set(recipe) == {"config", "stop", "checkpoint_every"}
            and "checkpoint_every" not in selector
            and isinstance(recipe["config"], dict),
            "invalid Python recipe",
        )
        stop = integer(recipe["stop"], 1, 256)
        period = integer(recipe["checkpoint_every"], 1, stop)
        config = recipe["config"]
        size = spec["state_bytes"]
    providers["engine"] = dict(info, manifest=spec)
    paths["engine"] = module

    def add(key, kind, binding):
        require(isinstance(binding, dict), "invalid role binding")
        params = binding.get("params", {})
        require(isinstance(params, dict) and len(encode(params)) <= 4096, "invalid role parameters")
        query = {k: v for k, v in binding.items() if k != "params"}
        require(query.get("state_schema", schema) == schema, "role state schema mismatch")
        query["state_schema"] = schema
        provider, manifest, location = resolve(registry, kind, query)
        if provider["api"] == "biosphere.c.v1":
            require(native and not params, "native observer requires a native engine and no params")
        providers[key] = dict(provider, manifest=manifest, params=params)
        paths[key] = location

    observers = selector["observers"]
    actions = selector.get("interventions", {})
    require(isinstance(observers, dict) and 1 <= len(observers) <= 8, "expected 1 to 8 observers")
    require(isinstance(actions, dict) and len(actions) <= 8, "expected at most 8 interventions")
    for key, binding in observers.items():
        add("observer/" + name(key), "observer", binding)
    for key, binding in actions.items():
        add("intervention/" + name(key), "intervention", binding)
    for kind in ("initializer", "controller"):
        if kind in selector:
            add(kind, kind, selector[kind])
    schedule = selector.get("schedule", [])
    require(isinstance(schedule, list) and len(schedule) <= 256, "invalid schedule")
    for event in schedule:
        require(
            isinstance(event, dict)
            and set(event) == {"tick", "action"}
            and event["action"] in actions,
            "unknown scheduled action",
        )
        integer(event["tick"], 1, stop)
    period_bytes = size + 8192 + period * 1024 + len(schedule) * 80
    plugin = {
        "api": "biosphere.composition.v1",
        "providers": providers,
        "stop": stop,
        "checkpoint_every": period,
        "schedule": schedule,
        "state_schema": schema,
        "state_bytes": size + 8192,
        "world_bytes": size,
        "segment_bytes": period_bytes + 16384,
        "measurements": {
            key: providers["observer/" + key]["measurement_type"] for key in observers
        },
    }
    require(len(encode(plugin)) <= 131072, "composition descriptor too large")
    t.update(engine=paths, plugin=plugin, profile="composition")
    call(binary, t, {"config": config})
    t["study"] = digest([plugin, recipe])
    t["jobs"] = [{"run_id": digest([t["study"], 0])}]
    t["storage"] = {"runs": 1, "projected_bytes": plugin["segment_bytes"] * (2 + stop // period)}
    return 128 if native else spec["host_mib"] + 64


def call(binary, t, request, lease=None):
    if t["profile"] == "environment":
        module, timeout = "runtime.environment", 60
    else:
        engine = t["plugin"]["providers"]["engine"]
        module = "runtime.composition"
        timeout = 30 if engine["api"] == "biosphere.c.v1" else engine["manifest"]["segment_seconds"]
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "result.json"
        payload = {
            "plugin": t["plugin"],
            "paths": t["engine"],
            "binary": str(binary),
            "request": request,
            "lease": lease,
        }
        with (Path(tmp) / "log").open("wb") as log:
            p = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    Path(__file__).with_name("entry.py"),
                    "--module",
                    module,
                    output,
                ],
                cwd=tmp,
                input=encode(payload).encode(),
                stdout=log,
                stderr=log,
                timeout=timeout,
                pass_fds=() if lease is None else (lease,),
                check=False,
            )
        if p.returncode:
            reason = (Path(tmp) / "log").read_bytes()[-512:].decode(errors="replace").strip()
            raise ValueError(f"composition exit {p.returncode}: {reason}")
        result = json.loads(read(output), object_pairs_hook=unique)
        require(
            isinstance(result, dict) and result.get("valid") is True, "invalid composition reply"
        )
        return result


def interval(binary, t, request, previous, native, lease):
    plugin = t["plugin"]
    first, last = request["first"], request["last"]
    reply = call(binary, t, request, lease)
    require(
        len(encode(reply["state"])) <= plugin["state_bytes"]
        and set(reply["series"]) == set(plugin["measurements"]),
        "invalid composition state or metrics",
    )
    for alias, kind in plugin["measurements"].items():
        values = reply["series"][alias]
        lo, hi = (0, 2**64) if kind == "uint64" else (-(2**63), 2**63)
        require(
            isinstance(values, list)
            and len(values) == last - first + 1
            and all(type(x) is int and lo <= x < hi for x in values),
            "invalid measurement series",
        )
        if previous is not None:
            require(values[0] == previous["series"][alias][-1], "inconsistent restored observation")
    trace = "exchanges" if t["profile"] == "environment" else "decisions"
    require(
        [event["tick"] for event in reply[trace]] == list(range(first + 1, last + 1)),
        "invalid decision interval",
    )
    if first == last and previous is not None:
        require(digest(reply["state"]) == digest(previous["state"]), "restored state mismatch")
    if t["profile"] == "environment":
        from .environment import verify_interval

        verify_interval(plugin, reply, first, last, previous)
    elif last > first:
        require(
            reply["decisions"][-1]["memory_sha256"] == digest(reply["state"]["memory"]),
            "controller checkpoint mismatch",
        )
    data = {key: reply[key] for key in ("state", "series", trace)}
    if native:
        frames = reply["views"]
        require(
            [f["tick"] for f in frames] == list(range(first, last + 1))
            and frames[-1] == reply["state"]["world"]
            and (previous is None or frames[0] == previous["state"]["world"]),
            "invalid composed views",
        )
        data["views"] = frames
    return data


def copy(value):
    return json.loads(encode(value))


def run(payload, check_action=None):
    plugin = payload["plugin"]
    providers = plugin["providers"]
    paths = payload["paths"]
    request = payload["request"]
    config = request["config"]
    native = providers["engine"]["api"] == "biosphere.c.v1"
    functions = {}
    observers = {}
    for key, provider in providers.items():
        path = Path(paths[key])
        if provider["api"] == "biosphere.c.v1":
            require(file_id(path / "plugin.so") == provider["sha256"], "changed library")
            if key != "engine":
                observers[key.split("/")[1]] = {"path": str(path), "manifest": provider["manifest"]}
            continue
        module = Path(f"provider-{len(functions)}.py")
        with path.open("rb") as stream:
            module.write_bytes(stream.read(MIB + 1))
        require(file_id(module) == provider["sha256"], "changed role module")
        api = runpy.run_path(str(module))
        if key == "engine":
            require(
                api["validate"](copy(config)) is True
                and callable(api["initial"])
                and callable(api["advance"]),
                "invalid engine",
            )
            functions[key] = api
        else:
            require(
                api["validate"](copy(config), copy(provider["params"])) is True,
                "invalid parameters for " + key,
            )
            function = api[FUNCTIONS[provider["kind"]]]
            require(callable(function), "invalid role function")
            functions[key] = function

    def role(key, *args):
        return functions[key](*copy(args), copy(providers[key]["params"]))

    def grid(**fields):
        path = Path("grid.json")
        path.write_text(
            encode(
                dict(
                    fields,
                    config=config,
                    engine=providers["engine"]["manifest"],
                    observers=observers,
                )
            )
        )
        return invoke(
            Path(payload["binary"]), "compose", paths["engine"], path, lease=payload["lease"]
        )

    if "first" not in request:
        if native:
            require(grid().get("valid") is True, "invalid native engine")
        return {"valid": True}
    first = request["first"]
    memory = None
    use_rule_initial = native and "initializer" not in functions and "state" not in request
    if "state" in request:
        world = request["state"]["world"]
        memory = request["state"]["memory"]
    elif "initializer" in functions:
        world = role("initializer", config)
    elif native:
        world = None
    else:
        world = functions["engine"]["initial"](copy(config))
    series = {k: [] for k in plugin["measurements"]}
    views = []
    decisions = []
    values = {}
    for tick in range(first, request["last"] + 1):
        if tick > first:
            chosen = None
            if "controller" in functions:
                decision = role("controller", values, tick, memory)
                require(
                    isinstance(decision, dict) and set(decision) == {"action", "memory"},
                    "invalid controller decision",
                )
                chosen = decision["action"]
                memory = copy(decision["memory"])
                require(len(encode(memory)) <= 4096, "controller memory exceeds bound")
                require(
                    chosen is None or "intervention/" + name(chosen) in functions,
                    "undeclared controller action",
                )
            scheduled = [e["action"] for e in plugin["schedule"] if e["tick"] == tick]
            for action in scheduled + ([] if chosen is None else [chosen]):
                world = role("intervention/" + action, world, tick)
                if check_action is not None:
                    check_action(world)
                require(
                    len(encode(world)) <= plugin["world_bytes"], "intervention state exceeds bound"
                )
            decisions.append(
                {
                    "tick": tick,
                    "scheduled": scheduled,
                    "action": chosen,
                    "memory_sha256": digest(memory),
                }
            )
            if "probe" in request:
                probe = request["probe"]
                candidate = role("intervention/" + probe["edit"]["action"], world, tick)
                require(
                    len(encode(candidate)) <= plugin["world_bytes"],
                    "intervention state exceeds bound",
                )
                check_action(candidate)
                decisions[-1]["probe"] = dict(probe, candidate=digest(candidate))
                if probe["applied"]:
                    world = candidate
            if not native:
                world = functions["engine"]["advance"](copy(world), tick, copy(config))
        values = {}
        if native:
            fields = {"first": tick if tick == first else tick - 1, "last": tick}
            if tick > first or not use_rule_initial:
                fields["state"] = world
            reply = grid(**fields)
            world = reply["state"]
            views.append(world)
            values = reply["measurements"]
        require(len(encode(world)) <= plugin["world_bytes"], "world exceeds bound")
        world = copy(world)
        for alias, kind in plugin["measurements"].items():
            if alias not in observers:
                values[alias] = role("observer/" + alias, world)
            value = values[alias]
            integer(
                value,
                0 if kind == "uint64" else -(2**63),
                2**64 - 1 if kind == "uint64" else 2**63 - 1,
            )
            series[alias].append(value)
    return {
        "valid": True,
        "state": {"world": world, "memory": memory},
        "series": series,
        "decisions": decisions,
        "views": views,
    }


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (2**20, 2**20))
    Path(sys.argv[1]).write_text(encode(run(json.loads(sys.stdin.buffer.read()))))
