"""Divide the initial mass between the two sites flanking the center."""


def validate(config, params):
    return not params and config["sites"] >= 3


def initial(config, params):
    heights = [0] * config["sites"]
    center = len(heights) // 2
    heights[center - 1] = config["grains"] // 2
    heights[center + 1] = config["grains"] - heights[center - 1]
    return heights
