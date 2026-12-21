"""Move up to one unit of incoming water into a sealed tank per local step."""

from fractions import Fraction


def validate(config):
    return config == {}


def initial(config):
    return {"inlet": "0", "tank": "0", "running": True, "cycles": 0}


def advance(state, tick, config):
    amount = min(1, Fraction(state["inlet"]))
    state["inlet"] = str(Fraction(state["inlet"]) - amount)
    state["tank"] = str(Fraction(state["tank"]) + amount)
    state["cycles"] += int(amount > 0)
    return state


def observe(state):
    return state["cycles"]
