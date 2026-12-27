"""Versioned, commit-time coupler parameters for checkpointed CPU environments."""

from .event_rng import Stream
from .plan import digest, encode, integer, name, require


def validate(schedule, providers, stop):
    require(
        isinstance(schedule, dict) and set(schedule) == {"seed", "commands"},
        "expected parameter seed and commands",
    )
    integer(schedule["seed"], 0)
    commands = schedule["commands"]
    require(isinstance(commands, list) and 1 <= len(commands) <= stop, "invalid parameter commands")
    last = 0
    for command in commands:
        require(
            isinstance(command, dict) and set(command) == {"tick", "node", "parameter", "choices"},
            "invalid parameter command",
        )
        last = integer(command["tick"], last + 1, stop)
        alias, key = name(command["node"]), name(command["parameter"])
        params = providers.get("coupler/" + alias, {}).get("params", {})
        require(key in params, "unknown coupler parameter")
        base = params[key]
        choices = command["choices"]
        require(
            type(base) in (int, str, bool)
            and len(encode(base)) <= 128
            and isinstance(choices, list)
            and 1 <= len(choices) <= 16
            and all(type(v) is type(base) and len(encode(v)) <= 128 for v in choices)
            and len(set(choices)) == len(choices),
            "invalid parameter choices",
        )


def initial(plugin):
    schedule = plugin["parameter_edits"]
    values = {}
    for command in schedule["commands"]:
        node, key = command["node"], command["parameter"]
        values[node + "/" + key] = plugin["providers"]["coupler/" + node]["params"][key]
    return {
        "version": 1,
        "schedule_sha256": digest(schedule),
        "cursor": 0,
        "values": values,
        "counters": dict.fromkeys(values, 0),
    }


def advance(schedule, prior, tick):
    """Consume at most one command without mutating the previous boundary."""
    cursor = prior["cursor"]
    commands = schedule["commands"]
    if cursor == len(commands) or commands[cursor]["tick"] != tick:
        return prior, None
    command = commands[cursor]
    node, key, choices = command["node"], command["parameter"], command["choices"]
    target = node + "/" + key
    counters = prior["counters"].copy()
    index = None
    choice = 0
    if len(choices) > 1:
        index = counters[target]
        choice = Stream(schedule["seed"], node, "mutation").bounded(tick, key, index, len(choices))
        counters[target] += 1
    values = prior["values"].copy()
    values[target] = choices[choice]
    receipt = {
        "command": cursor,
        "target": target,
        "before": prior["values"][target],
        "after": values[target],
        "draw_index": index,
    }
    return dict(prior, values=values, counters=counters, cursor=cursor + 1), receipt


def verify(plugin, state, tick, exchanges=()):
    """Check the saved cursor, values and draw counts against the immutable plan."""
    if "parameter_edits" not in plugin:
        require(
            "parameters" not in state and all("parameter_edit" not in e for e in exchanges),
            "unexpected parameter state",
        )
        return
    schedule = plugin["parameter_edits"]
    expected = initial(plugin)
    receipts = {}
    for command in schedule["commands"]:
        when = command["tick"]
        if when > tick:
            break
        expected, receipts[when] = advance(schedule, expected, when)
    require(encode(state.get("parameters")) == encode(expected), "inconsistent parameter snapshot")
    for event in exchanges:
        when = event["tick"]
        require(
            ("parameter_edit" in event) == (when in receipts)
            and encode(event.get("parameter_edit")) == encode(receipts.get(when)),
            "inconsistent parameter journal",
        )


def install(nodes, snapshot):
    updates = {}
    for target, value in snapshot["values"].items():
        alias, key = target.split("/")
        updates.setdefault(alias, {})[key] = value
    for alias, values in updates.items():
        nodes[alias].set_parameters(values)


def preflight(plugin, nodes):
    schedule = plugin["parameter_edits"]
    snapshot = initial(plugin)
    for command in schedule["commands"]:
        node, key = nodes[command["node"]], command["parameter"]
        for value in command["choices"]:
            node.set_parameters({key: value})
        snapshot, receipt = advance(schedule, snapshot, command["tick"])
        node.set_parameters({key: receipt["after"]})
    require(len(encode(snapshot)) <= 32768, "parameter snapshot exceeds bound")
