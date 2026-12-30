"""Two independent periodic signals. Simultaneous chimes retain source order."""


def validate(config):
    return (
        set(config) == {"periods"}
        and isinstance(config["periods"], list)
        and len(config["periods"]) <= 2
        and all(type(n) is int and 1 <= n <= 256 for n in config["periods"])
    )


def initial(config):
    return {"tick": 0, "periods": config["periods"]}


def advance(state, tick, config):
    if tick != state["tick"] + 1:
        raise ValueError("noncontiguous clock")
    return {**state, "tick": tick}


def observe(state):
    now = state["tick"]
    return [
        {"kind": f"bell.{i}", "value": now // period}
        for i, period in enumerate(state["periods"])
        if now and now % period == 0
    ]
