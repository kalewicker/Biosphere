"""Parallel toppling on a line with open ends. Each unstable site fires once per tick."""


def validate(config):
    return (
        set(config) == {"sites", "grains"}
        and type(config["sites"]) is int
        and 3 <= config["sites"] <= 127
        and type(config["grains"]) is int
        and 1 <= config["grains"] <= 10000
    )


def initial(config):
    line = [0] * config["sites"]
    line[len(line) // 2] = config["grains"]
    return line


def advance(state, tick, config):
    fires = [0] + [int(x >= 2) for x in state] + [0]
    return [x + fires[i] - 2 * fires[i + 1] + fires[i + 2] for i, x in enumerate(state)]


def observe(state):
    return sum(state)
