"""Sensitivity of directional power to pilot composition and unsupported outcomes."""

import math
from collections import defaultdict

from . import calibration
from .plan import encode


def completion_floor(valid, planned, alpha):
    """Invert the upper binomial tail for a one-sided lower confidence limit."""
    if valid == 0:
        return 0.0
    lo, hi = 0.0, 1.0
    coefficients = [(k, math.comb(planned, k)) for k in range(valid, planned + 1)]
    for _ in range(64):
        p = (lo + hi) / 2
        tail = math.fsum(c * p**k * (1 - p) ** (planned - k) for k, c in coefficients)
        if tail < alpha:
            lo = p
        else:
            hi = p
    return lo


class Sensitivity:
    """Reuse phase draws across allocations and identical leave-one-out pools."""

    def __init__(self, pilot, roster, spec, looks=1):
        self.spec = spec
        self.cache = {}
        self.variants = [([], pilot)]
        self.rates = {}
        alpha = 0.025 / looks / len(pilot["strata"])
        for label, group in pilot["strata"].items():
            planned = len(roster[label]["planned"])
            valid = group["valid"]
            self.rates[label] = {
                "planned": planned,
                "valid": valid,
                "lower": completion_floor(valid, planned, alpha),
            }
            # Equal rows yield the same reduced empirical distribution. Keep all IDs.
            duplicates = defaultdict(list)
            for i, row in enumerate(group["vectors"]):
                duplicates[encode(row)].append(i)
            for indices in duplicates.values():
                i = indices[0]
                rows = group["vectors"]
                strata = dict(pilot["strata"])
                strata[label] = {"vectors": rows[:i] + rows[i + 1 :]}
                ids = [roster[label]["valid"][j] for j in indices]
                self.variants.append((ids, {"strata": strata}))
        self.comparisons = 3 * len(self.variants)
        self.summary = {
            "method": "sensitivity.v1",
            "completion": self.rates,
            "per_stratum_alpha": alpha,
            "simulation_alpha": 0.025 / looks,
            "stress_probability": spec["stress_probability"],
            "omission_groups": [ids for ids, _ in self.variants[1:]],
        }

    def assess(self, allocation, empirical, radius):
        complete = 1.0
        for low, high in allocation.values():
            if high:
                complete *= self.rates["low"]["lower"] ** low * self.rates["high"]["lower"] ** high
            else:
                complete *= self.rates["paired"]["lower"] ** low
        modes = {}
        for mode in ("observed", "zero", "reversed"):
            worst = None
            omissions = []
            unstable_groups = []
            for index, (ids, pool) in enumerate(self.variants):
                if index == 0 and mode == "observed":
                    conditional = empirical["conditional_power"]
                    unstable = False
                else:
                    hits = (1 << self.spec["trials"]) - 1
                    unstable = False
                    for phase, (low, high) in allocation.items():
                        key = (mode, index, phase, low, high)
                        direction = empirical["phases"][phase]["mean"]
                        if key not in self.cache:
                            self.cache[key] = calibration.bootstrap(
                                pool, self.spec, phase, low, high, reference=direction, stress=mode
                            )
                        mask, aligned = self.cache[key]
                        unstable |= not aligned
                        hits &= mask
                    conditional = hits.bit_count() / self.spec["trials"]
                # Never switch the tested direction after dropping an influential founder.
                lower = 0 if unstable else max(0, conditional - radius) * complete
                if not index:
                    full = conditional
                else:
                    omissions.append(conditional)
                    if unstable:
                        unstable_groups.append(index - 1)
                if worst is None or (unstable, -conditional) > (
                    worst["unstable_direction"],
                    -worst["conditional_power"],
                ):
                    worst = {
                        "omitted_alternatives": ids,
                        "conditional_power": conditional,
                        "unstable_direction": unstable,
                        "lower": lower,
                    }
            modes[mode] = {
                "full_conditional_power": full,
                "omission_conditional_power": omissions,
                "unstable_groups": unstable_groups,
                "worst": worst,
            }
        limiting = min(modes, key=lambda k: modes[k]["worst"]["lower"])
        floor = modes[limiting]["worst"]["lower"]
        return {
            "completion_lower": complete,
            "modes": modes,
            "limiting": limiting,
            "lower": floor,
            "meets_target": floor >= self.spec["target_power"],
        }
