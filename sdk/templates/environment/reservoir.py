"""Release stored water into an outlet when either pump reports demand."""

from fractions import Fraction


def validate(config):
    return (
        set(config) == {"reserve", "outlet"}
        and all(type(n) is int and n >= 0 for n in config.values())
        and sum(config.values()) <= 64
    )


def initial(config):
    return {"reserve": str(config["reserve"]), "outlet": str(config["outlet"]), "release": False}


def advance(state, tick, config):
    if state["release"]:
        amount = min(Fraction(state["reserve"]), 2)
        state["reserve"] = str(Fraction(state["reserve"]) - amount)
        state["outlet"] = str(Fraction(state["outlet"]) + amount)
    return state


def observe(state):
    return int(Fraction(state["reserve"]))
