"""Registered S01 decision tails and descriptive seed-block contrasts."""

from collections import Counter
from fractions import Fraction
from math import comb
from statistics import fmean

from benchmarks.scaling import CLOCKS, KEYS, SEEDS, SIDES
from runtime.plan import require


def tails(n, k, p):
    def mass(i):
        return comb(n, i) * p**i * (1 - p) ** (n - i)

    return sum(mass(i) for i in range(k + 1)), sum(mass(i) for i in range(k, n + 1))


def decide(spatial, late):
    n = len(SEEDS)
    require(len(spatial) == len(late) == n and min(late) >= 0, "invalid contrast denominator")
    wins = sum(x > 0 for x in spatial)
    losses = sum(x < 0 for x in spatial)
    _, sign = tails(wins + losses, wins, Fraction(1, 2))
    gains = sum(x > 0 for x in late)
    low, high = tails(n, gains, Fraction(1, 5))
    alpha = Fraction(1, 60)
    status = "unresolved"
    if low <= alpha:
        status = "finite_window_saturation"
    elif high <= alpha:
        status = "continued_record_growth"
    return {
        "blocks": n,
        "per_tail_alpha": float(alpha),
        "spatial": {
            "wins": wins,
            "losses": losses,
            "ties": n - wins - losses,
            "mean": fmean(spatial),
            "p_upper": float(sign),
            "material_gain": sum(spatial) * 2 >= n and sign <= alpha,
        },
        "late": {
            "gains": gains,
            "mean": fmean(late),
            "p_lower": float(low),
            "p_upper": float(high),
            "status": status,
        },
    }


def summarize(rows):
    require([tuple(r["key"]) for r in rows] == KEYS, "incomplete or reordered roster")
    index = {}
    for row in rows:
        seed, side, mix = row["key"]
        require(type(mix) is bool and type(seed) is int and type(side) is int, "invalid key types")
        if not mix:
            initial = row["initial"]
        require(initial == row["initial"], "unpaired grids")
        require(tuple(r["tick"] for r in row["readings"]) == CLOCKS, "missing reading")
        prev = Counter()
        for r in row["readings"]:
            require(
                all(
                    type(r[k]) is int and r[k] >= prev[k]
                    for k in ("depth", "novelty", "joins", "cuts")
                )
                and 0 <= r["bonds"] == r["joins"] - r["cuts"] < 9 * side**2 // 16,
                "invalid readings",
            )
            index[seed, side, mix, r["tick"]] = r
            prev = r

    def change(a, b):
        return [index[(seed, *a)]["depth"] - index[(seed, *b)]["depth"] for seed in SEEDS]

    spatial = change((16, False, 384), (8, False, 384))
    late = change((16, False, 384), (16, False, 192))
    curves = []
    checks = {}
    for mix in (False, True):
        mode = "shuffled" if mix else "local"
        checks[mode] = {
            "3456_8_minus_4": fmean(change((8, mix, 96), (4, mix, 384))),
            "3456_16_minus_8": fmean(change((16, mix, 24), (8, mix, 96))),
            "13824_16_minus_8": fmean(change((16, mix, 96), (8, mix, 384))),
        }
        for side in SIDES:
            for t in CLOCKS:
                sample = [index[s, side, mix, t] for s in SEEDS]
                means = {
                    k: fmean(r[k] for r in sample)
                    for k in ("depth", "novelty", "bonds", "joins", "cuts")
                }
                hist = Counter(str(r["depth"]) for r in sample)
                point = {
                    "side": side,
                    "mode": mode,
                    "tick": t,
                    "depth_histogram": dict(hist),
                    **means,
                    "novelty_per_atom": means["novelty"] / (9 * side**2 // 16),
                }
                if t == 384:
                    point["late_gains"] = sum(
                        x > 0 for x in change((side, mix, 384), (side, mix, 192))
                    )
                    point["late_novelty"] = means["novelty"] - fmean(
                        index[s, side, mix, 192]["novelty"] for s in SEEDS
                    )
                curves.append(point)
    return {
        "decisions": decide(spatial, late),
        "curves": curves,
        "equal_atom_ticks": checks,
        "local_minus_shuffled": {
            str(s): fmean(change((s, False, 384), (s, True, 384))) for s in SIDES
        },
    }
