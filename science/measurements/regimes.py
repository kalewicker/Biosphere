"""Finite-window evidence rules for E06. No controller actions."""
import math
from .histograms import number

WINDOW = 4
MAX_PERIOD = 256


def classify(series, measurements):
    samples = series["samples"]
    flags, reasons, candidates = {}, [], []
    totals = [m["total"]["value"] for m in measurements]
    times = [s["time"] for s in samples]
    flags["observations"] = len(times)
    flags["horizon"] = [times[0], times[-1]]

    def finish():
        label = candidates[0] if candidates and not reasons else "unknown"
        return dict(primary=label, candidates=candidates, evidence=flags, reasons=reasons)

    if any(v is None for v in totals):
        reasons.extend(sorted({m["total"]["status"] for m in measurements if m["total"]["value"] is None}))
        reasons.append("producer: " + series["producer"])
        return finish()
    if series.get("representation_changed", False):
        reasons.append("representation_changed")
        return finish()
    if series["every"] != 1:
        reasons.append("sampling_alias_risk")
    if series.get("scheduled_event") is not None:
        reasons.append("scheduled_event")
    if series.get("autonomous") is not True:
        reasons.append("autonomy_unverified")
    if series.get("censored"):
        reasons.append("resource_censored")
    if len(samples) < WINDOW:
        reasons.append("insufficient_window")
        return finish()
    tail, sizes = samples[-WINDOW:], totals[-WINDOW:]
    growing = all(a < b for a, b in zip(sizes, sizes[1:]))
    flags["growing"] = growing
    if growing:
        if series.get("growth_model") == "double_live":
            flags["projected_next_total"] = 2*sizes[-1]
        else:
            flags["projected_next_total"] = 2*sizes[-1]-sizes[-2]
        if "budget" in series:
            budget = series["budget"]
            if not number(budget) or budget <= 0:
                reasons.append("invalid_budget")
            else:
                flags["budget_pressure"] = flags["projected_next_total"] > budget

    def values(key, window=tail):
        return [s.get(key) for s in window]

    def bounded(xs):
        return all(number(x) and 0 <= x <= 1 for x in xs)

    states = values("state", samples)
    full = series.get("state_scope") == "full"
    known = all(isinstance(v, str) and v for v in states)
    motion = any(s.get("moving") for s in tail)
    if known:
        suffix = states[-WINDOW:]
        flags["unchanged"] = len(set(suffix)) == 1
        if flags["unchanged"] and full and (len(set(sizes)) > 1 or motion or
                any(m["proportions"] != measurements[-1]["proportions"] for m in measurements[-WINDOW:])):
            reasons.append("inconsistent_full_state")
        if motion:
            flags["moving"] = True
        # Two repeat intervals beyond the initial pattern, without shifts.
        for p in range(2, min(MAX_PERIOD, len(states)//3)+1):
            cycle = states[-p:]
            if not flags["unchanged"] and len(set(cycle)) > 1 and states[-3*p:] == cycle*3:
                flags["period"] = p
                recent = [m["proportions"] for m in measurements[-3*p:]]
                if full and (totals[-3*p:] != totals[-p:]*3 or recent != recent[-p:]*3):
                    reasons.append("inconsistent_full_state")
                break

    viable = values("viable", samples)
    if series.get("viability"):
        if not all(type(v) is int and v >= 0 for v in viable):
            reasons.append("viability_unavailable")
        elif any(viable[:-2]) and viable[-2:] == [0, 0]:
            flags["loss_of_viability"] = True
            candidates.append("extinction")

    if flags.get("budget_pressure") and not series.get("censored"):
        candidates.append("runaway_growth")
    if "period" in flags and not motion and series.get("state_scope") in ("selected", "full"):
        candidates.append("periodic")
    if flags.get("unchanged") and full and not motion and not flags.get("loss_of_viability"):
        candidates.append("frozen")

    # One explicit dynamical test. The experiment supplies two logistic-map trajectories.
    if series.get("dynamics") == "logistic_r4":
        xs, ys = values("x", samples), values("perturbed", samples)
        if len(xs) < 32 or not bounded(xs+ys) or not 0 < abs(xs[0]-ys[0]) <= 1e-6:
            reasons.append("invalid_dynamics_test")
        elif not all(abs(4*a*(1-a)-b) <= 1e-12 for seq in (xs, ys) for a, b in zip(seq, seq[1:])):
            reasons.append("inconsistent_map")
        else:
            derivatives = [abs(4-8*x) for x in xs[:-1]]
            if all(derivatives):
                flags["finite_lyapunov"] = math.fsum(map(math.log, derivatives))/len(derivatives)
                flags["peak_separation"] = max(abs(a-b) for a, b in zip(xs, ys))
                if (flags["finite_lyapunov"] > 0 and flags["peak_separation"] >= .1
                        and len(set(xs)) == len(xs)):
                    candidates.append("chaotic_candidate")

    persistence, function = values("persistence"), values("function")
    if growing and bounded(persistence) and bounded(function):
        recent = measurements[-WINDOW:]
        # A single newly observed rare type blocks a plateau, even at negligible abundance.
        stable = (len({m["richness"]["value"] for m in recent}) == 1 and
                  all(m["js_divergence"]["value"] == 0 for m in recent[1:]) and
                  len(set(persistence)) == len(set(function)) == 1)
        flags["joint_plateau"] = stable
        if stable:
            candidates.append("growth_treadmill")

    exchange = values("exchange")
    if series.get("all_channels") is True and all(type(x) is int and x >= 0 for x in exchange):
        components = values("components")
        if (all(x == 0 for x in exchange) and all(isinstance(c, list) and len(c) >= 2 and
                len(set(c)) == len(c) and set(c) == set(components[0]) for c in components)):
            flags["persistent_components"] = len(components[0])
            flags["total_exchange"] = sum(exchange)
            candidates.append("fragmented_isolation")
        turnover = values("turnover")
        if (min(exchange) > 0 and bounded(turnover) and max(turnover) <= .1 and
                all(m["richness"]["value"] >= 2 for m in measurements[-WINDOW:])):
            flags["total_exchange"] = sum(exchange)
            flags["maximum_turnover"] = max(turnover)
            candidates.append("stable_ecology")

    change = series.get("change_time")
    if (series.get("prespecified_change") and series.get("all_trials") is True
            and type(change) is int and times[0] < change == tail[0]["time"]):
        trajectories = [values(k, samples) for k in ("score", "control", "sham")]
        if all(bounded(seq) for seq in trajectories):
            gains = [[v-seq[-WINDOW-1] for v in seq[-WINDOW:]] for seq in trajectories]
            flags["minimum_adjusted_gain"] = min(a-max(0, b, c) for a, b, c in zip(*gains))
            if flags["minimum_adjusted_gain"] > 0:
                candidates.append("adaptive_candidate")

    organization = values("organization", samples)
    retained = [m["time"] for m in measurements if (m["novelty"]["value"] or {}).get("retained")]
    flags["retention_times"] = retained
    if (series.get("structural_types") is True and bounded(organization) and min(organization) > 0
            and len(retained) >= 3 and len(set(totals)) == 1):
        candidates.append("generative_candidate")
    if not candidates and not reasons:
        reasons.append("motion_without_stationary_recurrence" if motion else "insufficient_evidence")
    if (("frozen" in candidates and len(candidates) > 1) or
            ("extinction" in candidates and len(candidates) > 1) or
            ("chaotic_candidate" in candidates and "periodic" in candidates)):
        reasons.append("conflicting_detectors")
    return finish()
