"""Replenish a low pile at most once every five ticks."""


def validate(config, params):
    return (
        set(params) == {"threshold"}
        and type(params["threshold"]) is int
        and params["threshold"] > 0
    )


def decide(measurements, tick, memory, params):
    last = -5 if memory is None else memory
    fire = measurements["mass"] < params["threshold"] and tick - last >= 5
    return {"action": "feed" if fire else None, "memory": tick if fire else last}
