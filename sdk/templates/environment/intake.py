from fractions import Fraction


def validate(config, params):
    return set(params) == {"rate"} and type(params["rate"]) is int and 1 <= params["rate"] <= 4


def expose(world, params):
    space = 4 - Fraction(world["inlet"])
    request = min(params["rate"], space) if world["running"] else 0
    return {
        "inlet": {"stock": world["inlet"], "request": str(request)},
        "tank": world["tank"],
        "hungry": request > 0,
        "cycles": world["cycles"],
    }


def apply(world, signals, deltas, params):
    world["inlet"] = str(Fraction(world["inlet"]) + Fraction(deltas["inlet"]))
    world["running"] = signals["enabled"]
    return world
