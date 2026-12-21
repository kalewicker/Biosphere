from fractions import Fraction


def validate(config, params):
    return params == {}


def expose(world, params):
    return {
        "reserve": world["reserve"],
        "outlet": world["outlet"],
        "enabled": Fraction(world["reserve"]) > 0 or Fraction(world["outlet"]) > 0,
    }


def apply(world, signals, deltas, params):
    world["outlet"] = str(Fraction(world["outlet"]) + Fraction(deltas["outlet"]))
    world["release"] = signals["left"] or signals["right"]
    return world
