def validate(config, params):
    return (
        set(params) == {"site", "amount"}
        and type(params["site"]) is int
        and 0 <= params["site"] < config["sites"]
        and type(params["amount"]) is int
        and 1 <= params["amount"] <= 100
    )


def apply(heights, tick, params):
    heights[params["site"]] += params["amount"]
    return heights
