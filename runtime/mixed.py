"""Snapshot-coupled dimensionless CPU laws at environment settlement."""

import math
from copy import deepcopy

from . import rule_registry as registry
from .event_rng import Stream
from .plan import encode, integer, name, require


def finite(x):
    require(
        type(x) in (int, float) and -1.7976931348623157e308 <= x <= 1.7976931348623157e308,
        "invalid mixed number",
    )
    return float(x)


def validate(spec, ports, stop):
    require(
        isinstance(spec, dict)
        and set(spec) - {"inheritance"}
        == {"version", "seed", "dt", "conflict", "initial", "sensors", "gates", "laws"},
        "invalid mixed descriptor",
    )
    integer(spec["version"], 1, 1)
    integer(spec["seed"], 0)
    dt = finite(spec["dt"])
    require(dt > 0 and spec["conflict"] in ("ranked", "reject"), "invalid mixed policy")
    for key, limit in (("initial", 8), ("laws", 8), ("sensors", 4), ("gates", 4)):
        require(
            isinstance(spec[key], dict) and 1 <= len(spec[key]) <= limit, "invalid mixed " + key
        )
    registers = spec["initial"]
    for key, x in registers.items():
        name(key)
        finite(x)

    def switch(port, output):
        require(
            isinstance(port, str)
            and port in ports
            and ports[port]["output"] is output
            and ports[port]["type"] == "bool"
            and ports[port]["unit"] == "switch",
            "expected switch port",
        )

    for key, port in spec["sensors"].items():
        require(name(key) not in registers, "ambiguous mixed input")
        switch(port, True)
    for port, gate in spec["gates"].items():
        switch(port, False)
        require(
            isinstance(gate, dict)
            and set(gate) == {"register", "threshold"}
            and name(gate["register"]) in registers,
            "invalid mixed gate",
        )
        finite(gate["threshold"])
    kinds = set()
    for key, law in spec["laws"].items():
        name(key)
        validate_law(spec, law, stop)
        kinds.add(law["kind"])
    if "inheritance" in spec:
        registry.validate(spec, ports, stop)
    require("euler" in kinds and len(kinds) > 1, "expected numerical and stochastic laws")


def validate_law(spec, law, stop):
    registers = spec["initial"]
    dt = spec["dt"]
    fields = {"kind", "period", "priority", "sampling", "input", "bias", "gain", "targets"}
    require(
        isinstance(law, dict) and law.get("kind") in ("euler", "probability", "hazard"),
        "unknown mixed law",
    )
    if law["kind"] != "euler":
        fields.update(("op", "value"))
        require(law.get("op") in ("add", "set"), "invalid jump operation")
        finite(law.get("value"))
    require(
        set(law) == fields and law["sampling"] in ("hold", "mean"),
        "invalid mixed law or sampling",
    )
    finite(integer(law["period"], 1, stop) * dt)
    integer(law["priority"], 0)
    require(name(law["input"]) in registers.keys() | spec["sensors"].keys(), "unknown mixed input")
    targets = law["targets"]
    require(
        isinstance(targets, list)
        and 1 <= len(targets) <= 8
        and all(name(k) in registers for k in targets)
        and len(set(targets)) == len(targets),
        "invalid mixed targets",
    )
    finite(law["bias"])
    if finite(law["gain"]) == 0:
        probability(law["kind"], finite(law["bias"]), dt * law["period"])


def probability(kind, rate, elapsed):
    if kind == "hazard":
        require(rate >= 0, "negative mixed hazard")
        return -math.expm1(-finite(rate * elapsed))
    if kind == "probability":
        require(0 <= rate <= 1, "invalid mixed probability")
        return rate


def initial(spec):
    state = {
        "values": {k: finite(v) for k, v in spec["initial"].items()},
        "sums": {k: 0.0 for k in spec["laws"]},
    }

    if "inheritance" in spec:
        state["registry"] = registry.initial(spec)
    return state


def check(spec, state, tick):
    if "inheritance" in spec:
        require(
            isinstance(state, dict) and isinstance(state.get("registry"), dict),
            "missing law registry",
        )
        samples = state["registry"].get("sensors")
        require(
            isinstance(samples, list) and len(samples) == tick, "incomplete inheritance history"
        )
        restored = initial(spec)
        for t, sample in enumerate(samples, 1):
            require(
                isinstance(sample, list) and all(type(x) is bool for x in sample),
                "invalid sensor history",
            )
            ports = dict(zip(sorted(set(spec["sensors"].values())), sample, strict=True))
            restored, _, _ = advance(spec, restored, ports, dict.fromkeys(spec["gates"], True), t)
        require(encode(restored) == encode(state), "generated-law replay mismatch")
        return
    require(isinstance(state, dict) and set(state) == {"values", "sums"}, "invalid mixed snapshot")
    for key, source in (("values", "initial"), ("sums", "laws")):
        require(
            isinstance(state[key], dict) and state[key].keys() == spec[source].keys(),
            "invalid mixed fields",
        )
        for k, x in state[key].items():
            finite(x)
            if key == "sums":
                law = spec["laws"][k]
                if law["sampling"] == "hold" or tick % law["period"] == 0:
                    require(x == 0, "unexpected partial sample")
    if tick == 0:
        require(encode(state) == encode(initial(spec)), "invalid mixed initial state")


def advance(spec, state, ports, signals, tick):
    old = state["values"]
    inputs = {**old, **{k: float(ports[p]) for k, p in spec["sensors"].items()}}
    gated = dict(signals)
    for port, gate in spec["gates"].items():
        gated[port] = signals[port] and old[gate["register"]] >= gate["threshold"]
    reg = None
    laws = spec["laws"]
    if "inheritance" in spec:
        reg = deepcopy(state["registry"])
        reg["sensors"].append([ports[k] for k in sorted(set(spec["sensors"].values()))])
        frozen = registry.active(reg, tick)
        laws = {k: v["program"] for k, v in frozen.items()}
    sums = {k: state["sums"].get(k, 0.0) for k in laws}
    rows = []
    for key, law in sorted(laws.items(), key=lambda pair: (-pair[1]["priority"], pair[0])):
        sample = inputs[law["input"]]
        period = law["period"]
        if law["sampling"] == "mean":
            sums[key] = finite(sums[key] + sample)
            sample = sums[key] / period
        age = tick - frozen[key]["created"] if reg else tick
        if age % period:
            continue
        sums[key] = 0.0
        if reg and not registry.claim(reg, spec["inheritance"]["limits"], key):
            rows.append({"law": key, "status": "exhausted"})
            continue
        elapsed = period * spec["dt"]
        rate = finite(finite(law["bias"]) + finite(law["gain"]) * sample)
        row = {
            "law": key,
            "sample": sample,
            "sequence": age // period,
            "targets": law["targets"],
            "status": "proposed",
        }
        rows.append(row)
        if law["kind"] == "euler":
            row.update(op="add", value=finite(rate * elapsed))
        else:
            p = probability(law["kind"], rate, elapsed)
            draw = Stream(
                spec["seed"],
                frozen[key]["id"] if reg and frozen[key]["created"] else key,
                "simulation",
            ).uniform(tick, "mixed", age // period)
            row.update(probability=p, draw=draw, op=law["op"], value=finite(law["value"]))
            if draw >= p:
                row["status"] = "miss"

    # A rejected multi-target proposal reserves nothing. Only additions commute
    # algebraically, and even those fold in rank order for floating point replay.
    owners = {}
    values = dict(old)
    for row in rows:
        if row["status"] in ("miss", "exhausted"):
            continue
        blockers = sorted(
            {
                owners[k]["law"]
                for k in row["targets"]
                if k in owners and "set" in (row["op"], owners[k]["op"])
            }
        )
        if blockers:
            require(spec["conflict"] == "ranked", "mixed write conflict")
            row.update(status="blocked", blockers=blockers)
            continue
        row["status"] = "accepted"
        for k in row["targets"]:
            owners.setdefault(k, row)
            values[k] = finite(values[k] + row["value"]) if row["op"] == "add" else row["value"]
    result = {"values": values, "sums": sums}
    record = {"laws": rows, "values": values}
    if reg:
        record["inheritance"] = registry.emit(
            spec, reg, frozen, tick, rows, lambda law: validate_law(spec, law, 64)
        )
        result["registry"] = reg
    return result, gated, record
