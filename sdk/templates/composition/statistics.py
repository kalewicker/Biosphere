def validate(config, params):
    return params in ({"metric": "mass"}, {"metric": "unstable"})


def observe(heights, params):
    if params["metric"] == "mass":
        return sum(heights)
    return sum(h >= 2 for h in heights)
