"""Close for one local update, then allow two updates before closing again."""

from fractions import Fraction


def validate(config, params):
    return not params


def observe(world, params):
    return int(Fraction(world["reserve"]))


def apply(world, tick, params):
    world["gate"] = not world["gate"]
    return world


def decide(measurements, tick, memory, params):
    phase = memory or 0
    switch = phase == 1 or (phase == 0 and measurements["level"] >= 2)
    return {
        "action": "toggle" if switch else None,
        "memory": (phase + 1) % 3 if switch or phase else 0,
    }
