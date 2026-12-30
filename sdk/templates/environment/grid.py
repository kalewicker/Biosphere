from fractions import Fraction


def validate(config, params):
    return not params


def expose(world, params):
    left, center, right = world["cells"]
    return {
        "left": left,
        "center": center,
        "right": right,
        "wet": Fraction(left) + Fraction(right) >= 1,
        "depleted": Fraction(center) < 1,
    }


def apply(world, signals, deltas, params):
    world["cells"] = [
        str(Fraction(x) + Fraction(deltas[k]))
        for x, k in zip(world["cells"], ("left", "center", "right"), strict=True)
    ]
    world["demand"] = [signals["west"], signals["east"]]
    return world
