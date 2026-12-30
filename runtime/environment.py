"""CPU environment with one atomic checkpoint for all local clocks and worlds."""

import json
import resource
import runpy
import sys
from contextlib import ExitStack
from pathlib import Path

from . import assembly, flows, mixed, parameter_edits, process_graph, subworlds
from .clock import Event, EventQueue
from .composition import call, copy
from .exchange import clear, inspect, totals, validate_ports
from .extensions import invoke, resolve
from .plan import MIB, digest, encode, file_id, integer, name, require, unique
from .process_ports import ProcessNode

CLOCK = {
    "unit": "tick",
    "origin": 0,
    "order": list(Event._fields),
    "phases": ["settle", "advance", "commit"],
    "stop_boundary": "committed_tick",
    "queue_version": 1,
}


def descriptor(path, data):
    require(
        set(data) == {"id", "version", "api", "module", "backend", "state_schema", "ports"}
        and data["backend"] == "cpu",
        "invalid coupler manifest",
    )
    for key in ("id", "version", "state_schema"):
        name(data[key])
    validate_ports(data["ports"])
    module = (path.parent / data["module"]).resolve(strict=True)
    require(module.is_file() and module.stat().st_size <= MIB, "invalid coupler module")
    info = {k: v for k, v in data.items() if k != "module"}
    info.update(
        kind="coupler",
        operation="exchange.v1",
        capabilities=["expose", "apply"],
        sha256=file_id(module),
    )
    return info, info, module


def plan(binary, t, registry, selector):
    nodes = selector["environment"]
    require(
        set(selector) == {"environment"} and isinstance(nodes, dict) and 2 <= len(nodes) <= 8,
        "expected 2 to 8 environment engines",
    )
    recipe = json.loads(t["input"], object_pairs_hook=unique)
    require(
        isinstance(recipe, dict)
        and set(recipe) - {"flows", "parameter_edits", "mixed", "lags", "subworlds"}
        == {"stop", "checkpoint_every", "config", "links"}
        and isinstance(recipe["config"], dict)
        and set(recipe["config"]) == set(nodes),
        "invalid environment recipe",
    )
    stop = integer(recipe["stop"], 1, 64)
    every = integer(recipe["checkpoint_every"], 1, min(stop, 16))
    links = recipe["links"]
    require(isinstance(links, dict) and 1 <= len(links) <= 16, "expected 1 to 16 links")
    providers, paths, periods, ports, metrics = {}, {}, {}, {}, {}
    assemblies = {}
    host = 64
    size = 32768 + (32768 if "parameter_edits" in recipe else 0)
    for alias, node in nodes.items():
        name(alias)
        require(
            isinstance(node, dict)
            and (
                set(node) == {"process", "period"}
                or set(node) - {"params"}
                in ({"engine", "coupler", "period"}, {"assembly", "coupler", "period"})
            ),
            "invalid environment node",
        )
        params = node.get("params", {})
        require(
            isinstance(params, dict) and len(encode(params)) <= 4096, "invalid coupling parameters"
        )
        period = periods[alias] = integer(node["period"], 1, stop)
        if "process" in node:
            role = "process/" + alias
            engine, spec, paths[role] = resolve(
                registry, "process", node["process"], ["ports", "checkpoint"]
            )
            providers[role] = coupler = engine
        else:
            selector = node.get("assembly", node)
            require(isinstance(selector, dict), "invalid assembly")
            engine, spec, paths["engine/" + alias] = resolve(
                registry,
                "engine",
                selector["engine"],
                ["checkpoint"],
                apis=("biosphere.engine.v1", "biosphere.c.v1"),
            )
            query = node["coupler"]
            require(
                isinstance(query, dict)
                and query.get("state_schema", engine["state_schema"]) == engine["state_schema"],
                "coupler state schema mismatch",
            )
            coupler, _, paths["coupler/" + alias] = resolve(
                registry, "coupler", dict(query, state_schema=engine["state_schema"])
            )
            providers["engine/" + alias] = dict(engine, manifest=spec)
            providers["coupler/" + alias] = dict(coupler, params=params)
        config = recipe["config"][alias]
        require(isinstance(config, dict), "invalid engine configuration")
        if engine["api"] == "biosphere.c.v1":
            require(
                config.get("steps") == stop // period and len(encode(config)) <= 16384,
                "native clock mismatch",
            )
            host += 64
            size += 512
        else:
            host += spec["host_mib"]
            size += spec["state_bytes"]
        if "assembly" in node:
            child, locations = assembly.bind(
                binary, registry, node, config, stop // period, engine["api"] == "biosphere.c.v1"
            )
            require(
                child["providers"]["engine"] == providers["engine/" + alias],
                "nested engine mismatch",
            )
            assemblies[alias] = child
            for role, provider in child["providers"].items():
                key = "assembly/" + alias + "/" + role
                providers[key] = provider
                paths[key] = locations[role]
            for metric, kind in child["measurements"].items():
                metrics[alias + "/@observer/" + metric] = kind
            host += 64
            size += 8192
        metrics[alias + "/@clock"] = "uint64"
        for side, group in coupler["ports"].items():
            for key, port in group.items():
                full = alias + "/" + key
                ports[full] = dict(port, output=side == "outputs")
                if side == "outputs" and port["type"] in ("int64", "uint64"):
                    metrics[full] = port["type"]
    if "mixed" in recipe:
        mixed.validate(recipe["mixed"], ports, stop)
        size += 8192
        if "inheritance" in recipe["mixed"]:
            from .rule_registry import STATE_BYTES

            size += STATE_BYTES
    if "subworlds" in recipe:
        subworlds.validate(recipe["subworlds"], ports, stop)
        size += subworlds.STATE_BYTES
    require(size <= 256 * 1024 and len(ports) <= 32, "environment exceeds state or port bound")
    require(
        set(links) == {k for k, p in ports.items() if not p["output"]},
        "every input requires one link",
    )
    lags = recipe.get("lags", {})
    issues, settlement = process_graph.inspect_links(ports, links, lags)
    if issues:
        raise ValueError(issues[0][1])
    immediate = {dst: links[dst] for dst, delay in lags.items() if delay == 0}
    require(
        not (immediate.keys() & recipe.get("mixed", {}).get("gates", {}).keys()),
        "mixed gates require delayed signals",
    )
    connected = {key.split("/")[0] for key in [*links, *links.values()]}
    require(connected == set(nodes), "unconnected engine")
    boundary = recipe.get("flows", {})
    flows.validate(boundary, ports, stop)
    segment = size + 32768 + every * 32768
    plugin = {
        "api": "biosphere.environment.v1",
        "providers": providers,
        "periods": periods,
        "clock": CLOCK,
        "ports": ports,
        "stop": stop,
        "checkpoint_every": every,
        "links": links,
        "measurements": metrics,
        "state_bytes": size,
        "segment_bytes": segment,
    }
    if "subworlds" in recipe:
        plugin["subworlds"] = recipe["subworlds"]
    if immediate:
        plugin.update(immediate=immediate, settlement=settlement)
    if "mixed" in recipe:
        plugin["mixed"] = recipe["mixed"]
    if "parameter_edits" in recipe:
        parameter_edits.validate(recipe["parameter_edits"], providers, stop)
        plugin["parameter_edits"] = recipe["parameter_edits"]
    if boundary:
        plugin["flows"] = boundary
    if assemblies:
        plugin["assemblies"] = assemblies
    require(len(encode(plugin)) <= 131072, "environment descriptor too large")
    t.update(engine=paths, plugin=plugin, profile="environment")
    call(binary, t, {"config": recipe["config"]})
    t["study"] = digest([plugin, recipe])
    t["jobs"] = [{"run_id": digest([t["study"], 0])}]
    t["storage"] = {"runs": 1, "projected_bytes": segment * (2 + stop // every) + 2 * stop * 32768}
    return host


def clocks(plugin, tick):
    return {key: tick // period for key, period in plugin["periods"].items()}


def scheduled(plugin, tick):
    # At a commit boundary only the next occurrence of each process is pending.
    pending = []
    if tick < plugin["stop"]:
        pending.extend([[tick + 1, 0, "settle", tick + 1], [tick + 1, 2, "commit", tick + 1]])
        for key, period in plugin["periods"].items():
            sequence = tick // period + 1
            if sequence * period <= plugin["stop"]:
                pending.append([sequence * period, 1, key, sequence])
    return {
        "version": 1,
        "last": [tick, 2, "commit", tick] if tick else None,
        "pending": sorted(pending),
    }


def restore_queue(plugin, state, tick):
    require(
        encode(state["tick"]) == encode(tick)
        and encode(state["clocks"]) == encode(clocks(plugin, tick)),
        "incoherent environment clocks",
    )
    expected = scheduled(plugin, tick)
    if "clock" not in plugin:
        # Legacy periodic worlds had no explicit pending work in their state.
        require("queue" not in state, "unexpected queue on legacy clock")
        return EventQueue.restore(expected)
    require(encode(plugin["clock"]) == encode(CLOCK), "unknown environment clock")
    queue = EventQueue.restore(state.get("queue"))
    require(queue.snapshot() == expected, "incoherent pending events")
    return queue


def verify_clock(plugin, reply, first, last):
    """Validate new segments and already published intervals on journal recovery."""
    state = reply["state"]
    restore_queue(plugin, state, last)
    parameter_edits.verify(plugin, state, last, reply["exchanges"])
    require(
        encode([item["tick"] for item in reply["exchanges"]])
        == encode(list(range(first + 1, last + 1))),
        "invalid exchange interval",
    )
    for event in reply["exchanges"]:
        if "clock" in plugin:
            tick = event["tick"]
            due = [
                [tick, 1, key, tick // period]
                for key, period in sorted(plugin["periods"].items())
                if tick % period == 0
            ]
            order = [[tick, 0, "settle", tick], *due, [tick, 2, "commit", tick]]
            require(encode(event.get("events")) == encode(order), "invalid clock trace")


def validate_snapshot(plugin, state):
    fields = {"tick", "clocks", "worlds", "ports"}
    for option, key in (
        ("subworlds", "subworlds"),
        ("clock", "queue"),
        ("assemblies", "assemblies"),
        ("flows", "spent"),
        ("parameter_edits", "parameters"),
        ("mixed", "mixed"),
    ):
        if option in plugin:
            fields.add(key)
    require(
        set(state) == fields
        and set(state["worlds"]) == set(plugin["periods"])
        and set(state.get("assemblies", {})) == set(plugin.get("assemblies", {}))
        and set(state.get("spent", {})) == set(plugin.get("flows", {}))
        and len(encode(state)) <= plugin["state_bytes"],
        "incoherent environment checkpoint",
    )
    if "mixed" in plugin:
        mixed.check(plugin["mixed"], state["mixed"], state["tick"])
    if "subworlds" in plugin:
        tick = integer(state["tick"], 0, plugin["stop"])
        require(
            digest(state["subworlds"]) == digest(subworlds.replay(plugin["subworlds"], tick)),
            "Invalid subworld snapshot",
        )


def verify_interval(plugin, reply, first, last, previous):
    """Check the recorded exchange against the prior checkpoint independently of provider code."""
    state = reply["state"]
    validate_snapshot(plugin, state)
    if previous is not None and first == last:
        require(digest(state) == digest(previous["state"]), "restored snapshot mismatch")
    verify_clock(plugin, reply, first, last)
    baseline = previous["state"] if previous else state
    prior = baseline["ports"]
    nested_worlds = baseline.get("subworlds")
    dynamics = baseline.get("mixed")
    spent = baseline.get("spent", {})
    nested = baseline.get("assemblies", {})
    memories = assembly.hashes(nested)
    snapshots = [{k: v["measurements"] for k, v in nested.items()}]
    observations = [prior]
    inspect(plugin["ports"], prior)
    for event in reply["exchanges"]:
        signals, changes, expected, rows = clear(plugin, prior)
        if "mixed" in plugin:
            dynamics, signals, record = mixed.advance(
                plugin["mixed"], dynamics, prior, signals, event["tick"]
            )
            require(encode(record) == encode(event.get("mixed")), "invalid mixed trace")
        else:
            require("mixed" not in event, "unexpected mixed trace")
        postings = []
        if "flows" in plugin:
            expected, spent, postings = flows.settle(plugin, prior, event["tick"], spent, changes)
            require(event["flows"] == postings, "invalid open-system posting")
        if "subworlds" in plugin:
            nested_worlds, record = subworlds.settle(
                plugin, nested_worlds, event["tick"], prior, changes, expected, rows, postings
            )
            require(digest(record) == digest(event.get("subworlds")), "Invalid subworld settlement")
        else:
            require("subworlds" not in event, "Unexpected subworld settlement")
        if "immediate" in plugin:
            settled = event["settled_ports"]
            require(inspect(plugin["ports"], settled)[0] == expected, "invalid settlement snapshot")
            for dst, src in plugin["immediate"].items():
                signals[dst] = settled[src]
        if "assemblies" in plugin:
            assembly.verify(plugin, event, memories)
            memories = {k: v["memory_sha256"] for k, v in event["assemblies"].items()}
            snapshots.append({k: v["measurements"] for k, v in event["assemblies"].items()})
        require(
            encode(event["signals"]) == encode(signals)
            and event["transfers"] == rows
            and event["clocks"] == clocks(plugin, event["tick"]),
            "invalid exchange trace",
        )
        prior = event["ports"]
        observations.append(prior)
        stocks, _ = inspect(plugin["ports"], prior)
        require(
            totals(plugin["ports"], stocks) == totals(plugin["ports"], expected),
            "resource imbalance",
        )
    require(digest(nested_worlds) == digest(state.get("subworlds")), "Subworld checkpoint mismatch")
    require(encode(state.get("mixed")) == encode(dynamics), "mixed checkpoint mismatch")
    require(state.get("spent", {}) == spent, "inconsistent flow budget")
    children = state.get("assemblies", {})
    require(
        assembly.hashes(children) == memories
        and snapshots[-1] == {k: v["measurements"] for k, v in children.items()},
        "inconsistent assembly checkpoint",
    )
    for key, series in reply["series"].items():
        if key.endswith("/@clock"):
            period = plugin["periods"][key.split("/")[0]]
            expected_series = [tick // period for tick in range(first, last + 1)]
        elif "/@observer/" in key:
            node, metric = key.split("/@observer/")
            expected_series = [sample[node][metric] for sample in snapshots]
        else:
            expected_series = [values[key] for values in observations]
        require(series == expected_series, "environment series mismatch")
    require(digest(prior) == digest(state["ports"]), "checkpoint port mismatch")
    if last > first:
        require(
            reply["exchanges"][-1]["state_sha256"] == digest(state), "incoherent final exchange"
        )


def load(payload, key):
    provider = payload["plugin"]["providers"][key]
    location = Path(payload["paths"][key])
    if provider["api"] == "biosphere.c.v1":
        require(file_id(location / "plugin.so") == provider["sha256"], "changed native provider")
        return None
    module = Path(key.replace("/", "-") + ".py")
    with location.open("rb") as stream:
        module.write_bytes(stream.read(MIB + 1))
    require(file_id(module) == provider["sha256"], "changed environment provider")
    return runpy.run_path(str(module))


class Node:
    def __init__(self, payload, key):
        self.key = key
        self.payload = payload
        self.config = payload["request"]["config"][key]
        specs = payload["plugin"]["providers"]
        self.spec = specs["engine/" + key]["manifest"]
        self.params = specs["coupler/" + key]["params"]
        self.child = (
            assembly.Assembly(payload, key, self.config)
            if key in payload["plugin"].get("assemblies", {})
            else None
        )
        self.engine = load(payload, "engine/" + key)
        self.adapter = load(payload, "coupler/" + key)
        if self.engine is None:
            require(self.grid().get("valid") is True, "invalid native config")
        else:
            require(
                self.engine["validate"](copy(self.config)) is True
                and callable(self.engine["initial"])
                and callable(self.engine["advance"]),
                "invalid engine " + key,
            )
        require(
            self.adapter["validate"](copy(self.config), copy(self.params)) is True
            and callable(self.adapter["expose"])
            and callable(self.adapter["apply"]),
            "invalid coupler " + key,
        )

    def set_parameters(self, values):
        updated = {**self.params, **values}
        require(
            len(encode(updated)) <= 4096
            and self.adapter["validate"](copy(self.config), copy(updated)) is True,
            "invalid coupler parameter for " + self.key,
        )
        self.params = updated

    def grid(self, **fields):
        request = Path("grid.json")
        request.write_text(encode(dict(fields, config=self.config, engine=self.spec, observers={})))
        return invoke(
            Path(self.payload["binary"]),
            "compose",
            self.payload["paths"]["engine/" + self.key],
            request,
            lease=self.payload["lease"],
        )

    def initial(self):
        if self.engine is None:
            return self.grid(first=0, last=0)["state"]
        return self.engine["initial"](copy(self.config))

    def advance(self, world, tick, due):
        if self.engine is None:
            return self.grid(first=tick - int(due), last=tick, state=world)["state"]
        return self.engine["advance"](copy(world), tick, copy(self.config)) if due else world

    def expose(self, world):
        require(
            len(encode(world)) <= (512 if self.engine is None else self.spec["state_bytes"]),
            "engine state exceeds bound",
        )
        values = self.adapter["expose"](copy(world), copy(self.params))
        require(isinstance(values, dict), "invalid coupler output")
        return {self.key + "/" + name(k): v for k, v in values.items()}

    def apply(self, world, signals, changes):
        def local(values):
            return {k.split("/")[1]: v for k, v in values.items() if k.startswith(self.key + "/")}

        return self.adapter["apply"](
            copy(world),
            copy(local(signals)),
            {k: str(v) for k, v in local(changes).items()},
            copy(self.params),
        )


def expose(nodes, worlds):
    return {
        port: value
        for key, node in nodes.items()
        for port, value in node.expose(worlds[key]).items()
    }


def check_actions(ports, node, expected):
    local = {k: p for k, p in ports.items() if k.startswith(node.key + "/")}
    before = totals(local, {k: v for k, v in expected.items() if k in local})

    def check(world):
        stocks, _ = inspect(local, node.expose(world))
        require(totals(local, stocks) == before, "intervention changed resource inventory")

    return check


def step(plugin, nodes, state, queue):
    tick = state["tick"] + 1
    order = []

    def dispatch(period):
        event = queue.dispatch()
        require(event.logical_time == tick, "unexpected event time")
        order.append(list(event))
        if tick + period <= plugin["stop"]:
            queue.schedule(
                Event(tick + period, event.phase, event.process_id, event.event_sequence + 1)
            )
        return event

    require(dispatch(1) == Event(tick, 0, "settle", tick), "missing settlement")
    ports = plugin["ports"]
    signals, changes, expected, rows = clear(plugin, state["ports"])
    if "mixed" in plugin:
        dynamics, signals, mixed_record = mixed.advance(
            plugin["mixed"], state["mixed"], state["ports"], signals, tick
        )
    postings = []
    if "flows" in plugin:
        expected, spent, postings = flows.settle(
            plugin, state["ports"], tick, state["spent"], changes
        )
    if "subworlds" in plugin:
        nested_worlds, nested_record = subworlds.settle(
            plugin, state["subworlds"], tick, state["ports"], changes, expected, rows, postings
        )
    staged = {}
    settled = {}
    for key in plugin.get("settlement", nodes):
        node = nodes[key]
        for dst, src in plugin.get("immediate", {}).items():
            if dst.split("/")[0] == key:
                signals[dst] = settled[src]
        staged[key] = node.apply(state["worlds"][key], signals, changes)
        if "immediate" in plugin:
            settled.update(node.expose(staged[key]))
    if "immediate" not in plugin:
        settled = expose(nodes, staged)
    stocks, _ = inspect(ports, settled)
    require(stocks == expected, "coupler did not apply exact settlement")
    local = state["clocks"].copy()
    probe = plugin.get("probes", {}).get(str(tick), {})
    receipt = None
    if probe.get("tick") == tick and "flow" in probe["edit"]:
        receipt = dict(probe, candidate=probe["edit"]["amount"])
    worlds, children, records = {}, {}, {}

    def sample(key, due):
        nonlocal receipt
        node = nodes[key]
        if node.child is None:
            worlds[key] = node.advance(staged[key], local[key], due)
            return
        memory = state["assemblies"][key]["memory"]
        check = check_actions(ports, node, expected)
        worlds[key], child, decision = node.child.sample(
            local[key], staged[key], memory, due, check=check
        )
        if decision and "probe" in decision:
            receipt = decision.pop("probe")
        children[key] = child
        records[key] = {
            "decision": decision,
            "measurements": child["measurements"],
            "memory_sha256": digest(child["memory"]),
        }

    while (pending := queue.peek()) and pending.logical_time == tick and pending.phase == 1:
        key = pending.process_id
        event = dispatch(plugin["periods"][key])
        local[key] = event.event_sequence
        sample(key, True)
    # Idle nodes still expose their settled inputs and observer measurements.
    for key in nodes:
        if key not in worlds:
            sample(key, False)
    require(dispatch(1) == Event(tick, 2, "commit", tick), "missing commit")
    edit = None
    if "parameter_edits" in plugin:
        parameters, edit = parameter_edits.advance(
            plugin["parameter_edits"], state["parameters"], tick
        )
        if edit:
            before, _ = inspect(ports, expose(nodes, worlds))
            alias, key = edit["target"].split("/")
            nodes[alias].set_parameters({key: edit["after"]})
    values = expose(nodes, worlds)
    stocks, _ = inspect(ports, values)
    if edit:
        require(stocks == before, "parameter edit changed stocks")
    require(totals(ports, stocks) == totals(ports, expected), "engine resource imbalance")
    result = {"worlds": worlds, "ports": values, "clocks": local, "tick": tick}
    if "subworlds" in plugin:
        result["subworlds"] = nested_worlds
    if "mixed" in plugin:
        result["mixed"] = dynamics
    if "parameter_edits" in plugin:
        result["parameters"] = parameters
    if "clock" in plugin:
        result["queue"] = queue.snapshot()
    if children:
        result["assemblies"] = children
    if "flows" in plugin:
        result["spent"] = spent
    event = {
        "tick": tick,
        "signals": signals,
        "transfers": rows,
        "clocks": local,
        "ports": values,
        "state_sha256": digest(result),
    }
    if "subworlds" in plugin:
        event["subworlds"] = nested_record
    if "clock" in plugin:
        event["events"] = order
    if "immediate" in plugin:
        event["settled_ports"] = settled
    if "mixed" in plugin:
        event["mixed"] = mixed_record
    if edit:
        event["parameter_edit"] = edit
    if receipt:
        event["probe"] = receipt
    if children:
        event["assemblies"] = records
    if "flows" in plugin:
        event["flows"] = postings
    require(len(encode(event)) <= 32768, "exchange record exceeds bound")
    return result, event


def run(payload):
    plugin = payload["plugin"]
    request = payload["request"]
    with ExitStack() as stack:
        nodes = {
            key: ProcessNode(payload, key, stack)
            if "process/" + key in plugin["providers"]
            else Node(payload, key)
            for key in sorted(plugin["periods"])
        }
        result = simulate(plugin, request, nodes)
        for node in nodes.values():
            if isinstance(node, ProcessNode):
                node.finish()
        return result


def simulate(plugin, request, nodes):
    if "first" not in request:
        if "parameter_edits" in plugin:
            parameter_edits.preflight(plugin, nodes)
        return {"valid": True}
    first = request["first"]
    if "state" in request:
        state = request["state"]
        validate_snapshot(plugin, state)
        queue = restore_queue(plugin, state, first)
        parameter_edits.verify(plugin, state, first)
        if "parameter_edits" in plugin:
            parameter_edits.install(nodes, state["parameters"])
        for key, node in nodes.items():
            if node.child is not None:
                child = state["assemblies"][key]
                world = state["worlds"][key]
                observed, restored, _ = node.child.sample(
                    state["clocks"][key], world, child["memory"]
                )
                require(
                    digest(observed) == digest(world) and digest(child) == digest(restored),
                    "nested restore mismatch",
                )
            elif isinstance(node, ProcessNode):
                node.restore(state["worlds"][key])
            elif node.engine is None:
                world = state["worlds"][key]
                require(
                    node.advance(world, state["clocks"][key], False) == world,
                    "native restore mismatch",
                )
        require(
            digest(expose(nodes, state["worlds"])) == digest(state["ports"]),
            "environment restore mismatch",
        )
    else:
        require(first == 0, "missing environment checkpoint")
        worlds, children = {}, {}
        for key, node in nodes.items():
            if node.child is None:
                worlds[key] = node.initial()
            else:
                worlds[key], children[key], _ = node.child.sample(0, initial=True)
        state = {
            "worlds": worlds,
            "tick": 0,
            "ports": expose(nodes, worlds),
            "clocks": clocks(plugin, 0),
        }
        if "subworlds" in plugin:
            state["subworlds"] = subworlds.initial()
        if "mixed" in plugin:
            state["mixed"] = mixed.initial(plugin["mixed"])
        if "parameter_edits" in plugin:
            state["parameters"] = parameter_edits.initial(plugin)
        if "clock" in plugin:
            state["queue"] = scheduled(plugin, 0)
        queue = restore_queue(plugin, state, 0)
        if children:
            state["assemblies"] = children
        if "flows" in plugin:
            state["spent"] = dict.fromkeys(plugin["flows"], "0")
    inspect(plugin["ports"], state["ports"])
    series = {k: [] for k in plugin["measurements"]}
    events = []
    for tick in range(first, request["last"] + 1):
        if tick > first:
            state, event = step(plugin, nodes, state, queue)
            events.append(event)
        for key, values in series.items():
            if "/@observer/" in key:
                alias, metric = key.split("/@observer/")
                values.append(state["assemblies"][alias]["measurements"][metric])
                continue
            values.append(
                state["clocks"][key.split("/")[0]]
                if key.endswith("/@clock")
                else state["ports"][key]
            )
    return {"valid": True, "series": series, "exchanges": events, "state": state}


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (MIB, MIB))
    Path(sys.argv[1]).write_text(encode(run(json.loads(sys.stdin.buffer.read()))))
