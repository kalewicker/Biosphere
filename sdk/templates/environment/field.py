"""Three reservoir cells with demand-dependent conservative diffusion."""

from fractions import Fraction


def validate(config):
    return (
        set(config) == {"cells"}
        and isinstance(config["cells"], list)
        and len(config["cells"]) == 3
        and all(type(x) is int and x >= 0 for x in config["cells"])
        and sum(config["cells"]) <= 64
    )


def initial(config):
    return {"cells": list(map(str, config["cells"])), "demand": [False, False], "steps": 0}


def advance(state, tick, config):
    left, center, right = map(Fraction, state["cells"])
    west, east = state["demand"]
    a = (center - left) / (4 if west else 8)
    b = (center - right) / (4 if east else 8)
    state["cells"] = list(map(str, (left + a, center - a - b, right + b)))
    state["steps"] += 1
    return state


def observe(state):
    return state["steps"]
