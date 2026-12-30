"""Delay-line reservoir with a local perceptron readout."""


def initial(config):
    width = config["width"]
    if type(width) is not int or not 2 <= width <= 8:
        raise ValueError("expected width from 2 to 8")
    return {
        "encoding": config,
        "development": [[int(i == j + 1) for j in range(width)] for i in range(width)],
        "learned": [0] * width,
        "transient": [0] * width,
    }


def step(state, signal, feedback):
    previous = state["transient"]
    units = [sum(a * b for a, b in zip(row, previous, strict=True)) for row in state["development"]]
    units[0] = signal
    state["transient"] = units
    weights = state["learned"]
    prediction = 1 if sum(a * b for a, b in zip(weights, units, strict=True)) >= 0 else -1
    if feedback is not None and prediction != feedback:
        state["learned"] = [a + feedback * b for a, b in zip(weights, units, strict=True)]
    return state, prediction


def reset(state, policy):
    fresh = initial(state["encoding"])
    if policy == "episode":
        fresh["learned"] = state["learned"]
    return fresh
