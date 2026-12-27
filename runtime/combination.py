"""Rank typed connections from public solo assays, then lock a short-screen winner."""

from itertools import product
from random import Random
from statistics import correlation, fmean

from .assembler import detect
from .plan import digest, require

SHORT = (401, 402)
EXTRA = 403
CALIBRATE = (501, 502, 503, 504)
CONFIRM = tuple(range(601, 607))


def measure(history, horizon):
    result = detect(history, 2, horizon=horizon)
    reuse = result["reuse_depth"]
    return {
        "depth": reuse["maximum"],
        "constructed": sum(n for k, n in reuse["types_per_level"].items() if k != "0"),
        "history": digest(history),
    }


def assay(lab, profiles, seeds, horizon):
    result = {}
    for profile in sorted(profiles):
        runs = {}
        for seed in seeds:
            history, supply, demand = lab.isolate(profile, seed, horizon)
            run = measure(history, horizon)
            run["joins"] = sum(e["key"][1] == "join" for frame in history for e in frame)
            run["arrivals"] = sum(
                e["key"][1] in ("init", "feed") for frame in history for e in frame
            )
            require(
                bool(supply) != bool(demand) and run["arrivals"] == (horizon + 1) * len(supply),
                "unexpected solo flux",
            )
            require(
                all(
                    sorted(e["output"] for e in frame if e["key"][1] in ("init", "feed"))
                    == sorted(supply)
                    for frame in history
                ),
                "unverified supply",
            )
            runs[str(seed)] = run
            if profile in result:
                require(
                    (supply, demand) == (result[profile]["supply"], result[profile]["demand"]),
                    "unstable port",
                )
            result[profile] = {
                "supply": supply,
                "demand": demand,
                "runs": runs,
                "limitation": "unused_supply" if supply else "missing_input",
            }
        require(
            all(r["joins"] == 0 and not r["constructed"] for r in runs.values()),
            "solo assembly detected",
        )
    return result


def prescribe(solos, cables):
    rng = Random(701)
    plans = {}
    for source, receiver in product(sorted(solos), repeat=2):
        supply, demand = solos[source]["supply"], solos[receiver]["demand"]
        if not supply or not demand:
            continue
        compatible = [c for c in cables if all(k == demand[c[i]] for i, k in enumerate(supply))]
        if not compatible:
            continue
        proposed = min(compatible)
        control = rng.choice([c for c in cables if c != proposed])
        plans[source + "-" + receiver] = {
            "source": source,
            "receiver": receiver,
            "proposal": proposed,
            "random": control,
            "prediction": "enable_joins" if len(set(supply)) >= 2 else "insufficient_variety",
        }
    return plans


class Experiment:
    def __init__(self, lab, solos, horizon):
        self.lab, self.solos, self.horizon = lab, solos, horizon
        self.cache = {}

    def compare(self, plan, setting, seed):
        a, b = plan["source"], plan["receiver"]

        def run(cable):
            key = (a, b, tuple(cable), setting["interval"], seed)
            if key not in self.cache:
                history, counts = self.lab.connect(*key, self.horizon)
                require(
                    counts["offered"] == counts["rejected"] + counts["delivered"]
                    and counts["offered"]
                    == (self.horizon // setting["interval"] + 1) * len(self.solos[a]["supply"])
                    and counts["delivered"]
                    == sum(e["key"][1] in ("init", "feed") for frame in history for e in frame),
                    "inconsistent transfer accounting",
                )
                self.cache[key] = {**measure(history, self.horizon), **counts}
            return self.cache[key]

        candidate = run(setting["cable"])
        null = self.lab.shuffle(seed)
        shuffled = run(null)
        depth = candidate["depth"] or 0
        solo = max(self.solos[k]["runs"][str(seed)]["depth"] or 0 for k in (a, b))
        return {
            "seed": seed,
            "coupled": candidate,
            "solo": solo,
            "shuffled_cable": null,
            "shuffled": shuffled,
            "gains": [depth - solo, depth - (shuffled["depth"] or 0)],
        }


def score(rows):
    means = list(map(fmean, zip(*(r["gains"] for r in rows))))
    return {
        "means": means,
        "score": min(means),
        "constructed": fmean(r["coupled"]["constructed"] for r in rows),
        "wins": sum(min(r["gains"]) > 0 for r in rows),
    }


def rank_key(row):
    return (-row["score"], -row["constructed"], row["key"])


def screen(lab, profiles):
    solos = assay(lab, profiles, (*SHORT, EXTRA), 24)
    plans = prescribe(solos, lab.CABLES)
    require(len(plans) == 16, "incomplete calibration menu")
    experiment = Experiment(lab, solos, 24)
    rows = []
    for pair, plan in plans.items():
        for arm, interval in product(("proposal", "random"), (1, 2, 4)):
            setting = {
                "key": f"{pair}/{arm}/{interval}",
                "pair": pair,
                "cable": plan[arm],
                "interval": interval,
            }
            trials = [experiment.compare(plan, setting, seed) for seed in SHORT]
            rows.append(
                {"key": setting["key"], "setting": setting, "trials": trials, **score(trials)}
            )
    ordered = sorted(rows, key=rank_key)
    extra = ordered[:6] + Random(702).sample(ordered[6:], 2)
    for i, row in enumerate(extra):
        setting = row["setting"]
        row["allocation"] = "rank" if i < 6 else "random"
        row["trials"].append(experiment.compare(plans[setting["pair"]], setting, EXTRA))
        row.update(score(row["trials"]))
    frozen = {}
    for row in sorted(rows, key=rank_key):
        setting = row["setting"]
        frozen.setdefault(setting["pair"], setting)
    winner = min(rows, key=rank_key)["setting"]
    return {
        "isolated": solos,
        "plans": plans,
        "rows": rows,
        "frozen": frozen,
        "winner": winner,
        "selection_digest": digest([plans, rows, frozen, winner]),
    }


def midranks(values):
    return [1 + sum(y < x for y in values) + (values.count(x) - 1) / 2 for x in values]


def spearman(x, y):
    require(len(x) == len(y) and len(x) > 1, "invalid calibration denominator")
    if len(set(x)) < 2 or len(set(y)) < 2:
        return None
    return correlation(midranks(x), midranks(y))


def validate(lab, profiles, short):
    frozen, winner = short["frozen"], short["winner"]
    require(
        digest([short["plans"], short["rows"], frozen, winner]) == short["selection_digest"],
        "changed selection",
    )
    scores = {r["key"]: r["score"] for r in short["rows"]}
    solos = assay(lab, profiles, CALIBRATE, 48)
    experiment = Experiment(lab, solos, 48)
    comparisons = []
    for pair, setting in sorted(frozen.items()):
        trials = [experiment.compare(short["plans"][pair], setting, seed) for seed in CALIBRATE]
        comparisons.append(
            {
                "key": setting["key"],
                "pair": pair,
                "short": scores[setting["key"]],
                "trials": trials,
                **score(trials),
            }
        )
    rho = spearman([r["short"] for r in comparisons], [r["score"] for r in comparisons])
    diverse = [r for r in comparisons if short["plans"][r["pair"]]["prediction"] == "enable_joins"]
    conditional = spearman([r["short"] for r in diverse], [r["score"] for r in diverse])
    plan = short["plans"][winner["pair"]]
    halves = assay(lab, [plan["source"], plan["receiver"]], CONFIRM, 48)
    experiment = Experiment(lab, halves, 48)
    trials = [experiment.compare(plan, winner, seed) for seed in CONFIRM]
    return {
        "isolated": solos,
        "comparisons": comparisons,
        "spearman": rho,
        "diverse_only_spearman": conditional,
    }, {"isolated": halves, "trials": trials, **score(trials)}
