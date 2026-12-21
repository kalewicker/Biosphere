"""Extend the reservoir with a second account and a controllable valve."""

from fractions import Fraction


def validate(config, params):
    return not params


def initial(config, params):
    return {
        "reserve": str(config["reserve"]),
        "outlet": str(config["outlet"]),
        "release": False,
        "gate": True,
        "filtered": "0",
    }


def expose(world, params):
    return {key: world[key] for key in ("reserve", "outlet", "filtered")} | {
        "enabled": world["gate"]
    }


def apply(world, signals, deltas, params):
    for port, delta in deltas.items():
        world[port] = str(Fraction(world[port]) + Fraction(delta))
    world["release"] = signals["left"] or signals["right"]
    return world
