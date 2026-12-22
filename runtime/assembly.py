"""Embed the standalone composition contract on one environment node's local clock."""

from . import composition
from .plan import digest, encode, require


def bind(binary, registry, node, config, stop, native):
    selector = node["assembly"]
    require("checkpoint_every" not in selector, "environment owns nested checkpoints")
    if native:
        selector = dict(selector, checkpoint_every=stop)
        recipe = config
    else:
        recipe = {"config": config, "stop": stop, "checkpoint_every": stop}
    child = {"input": encode(recipe)}
    composition.plan(binary, child, registry, selector)
    return child["plugin"], child["engine"]


class Assembly:
    def __init__(self, payload, key, config):
        self.plugin = payload["plugin"]["assemblies"][key]
        self.config = config
        self.probe = payload["plugin"].get("probe", {})
        self.period = payload["plugin"]["periods"][key]
        self.key = key
        self.payload = {
            "plugin": self.plugin,
            "binary": payload["binary"],
            "lease": payload["lease"],
            "paths": {
                role: payload["paths"]["assembly/" + key + "/" + role]
                for role in self.plugin["providers"]
            },
        }

    def sample(self, tick, world=None, memory=None, due=False, initial=False, check=None):
        first = tick - int(due)
        request = {"config": self.config, "first": first, "last": tick}
        if (
            due
            and self.probe.get("tick") == tick * self.period
            and self.probe["edit"].get("node") == self.key
        ):
            request["probe"] = self.probe
        if not initial:
            request["state"] = {"world": world, "memory": memory}
        result = composition.run(dict(self.payload, request=request), check)
        state = result["state"]
        readings = {k: v[-1] for k, v in result["series"].items()}
        decision = None
        if due:
            decision = result["decisions"][0]
            decision["inputs"] = {k: v[0] for k, v in result["series"].items()}
        return state["world"], {"memory": state["memory"], "measurements": readings}, decision


def verify(plugin, event, prior):
    bindings = plugin["assemblies"]
    require(set(event["assemblies"]) == set(bindings), "missing assembly trace")
    for key, binding in bindings.items():
        record = event["assemblies"][key]
        decision = record["decision"]
        due = event["tick"] % plugin["periods"][key] == 0
        require(
            set(record["measurements"]) == set(binding["measurements"]),
            "missing nested measurement",
        )
        if due:
            tick = event["clocks"][key]
            scheduled = [e["action"] for e in binding["schedule"] if e["tick"] == tick]
            require(
                decision
                and decision["tick"] == tick
                and decision["scheduled"] == scheduled
                and decision["memory_sha256"] == record["memory_sha256"]
                and set(decision["inputs"]) == set(binding["measurements"])
                and (
                    decision["action"] is None
                    or "intervention/" + decision["action"] in binding["providers"]
                ),
                "invalid nested decision",
            )
        else:
            require(
                decision is None and record["memory_sha256"] == prior[key],
                "idle controller changed",
            )


def hashes(states):
    return {k: digest(v["memory"]) for k, v in states.items()}
