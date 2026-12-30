"""EVO07/MET09. Delayed cue controls over the unchanged E09 CPU readout."""

import json
from copy import deepcopy
from fractions import Fraction

from runtime.plan import digest, integer, require

from .model import CFG, initial, lesion
from .study import execute

DESIGN = {
    "version": "biosphere.delayed.v1",
    "train_delays": [1, 2],
    "test_delays": [3, 5],
    "blocks": ["parent_A", "train_A", "train_B", "repair_B"],
    "block_size": 64,
    "probe_every": 16,
    "threshold": "3/4",
    "founders": CFG["founders"],
    "arms": [
        "growing",
        "static",
        "frozen",
        "frozen_start",
        "shuffled",
        "inherited",
        "inherited_frozen",
    ],
}


def _key(*parts):
    return digest([DESIGN["version"], *parts])


def deck():
    """Each delay and label is balanced. No raw cue repeats across blocks."""
    used = set()
    readouts = set()
    result = {}
    for block in [*DESIGN["blocks"], "test_A", "test_B"]:
        test = block.startswith("test")
        delays = DESIGN["test_delays" if test else "train_delays"]
        n = DESIGN["block_size"] * (2 if test else 1)
        cases = []
        for i in range(n):
            delay = delays[(i // 2) % 2]
            noise = [int(_key(block, "noise", i, j)[:3], 16) for j in range(delay)]
            if test:
                noise[1::2] = noise[0 : delay - 1 : 2]
            for retry in range(4096):
                cue = (int(_key(block, "cue", i, retry)[:4], 16) & 4094) | (i % 2)
                case = [cue, *noise]
                feature = recall(case)
                if cue not in used and feature not in readouts:
                    used.add(cue)
                    readouts.add(feature)
                    cases.append(case)
                    break
            else:
                raise ValueError("exhausted disjoint cue search")
        result[block] = sorted(cases, key=lambda x: _key(block, "order", x[0]))
    return result


def recall(case):
    """Fixed sensory accumulator. The recall marker reads signs without a further update."""
    activity = [4 if case[0] & (1 << i) else -4 for i in range(12)]
    for mask in case[1:]:
        for i in range(12):
            activity[i] += 1 if mask & (1 << i) else -1
    return sum(1 << i for i, x in enumerate(activity) if x >= 0)


def labels(block, cases):
    polarity = 1 if block.endswith("_A") else -1
    return [polarity * (1 if case[0] & 1 else -1) for case in cases]


def retention(after_a, prior, final):
    require(prior and all(0 <= x <= 1 for x in [after_a, *prior, final]), "invalid accuracy")
    return {"change": str(final - after_a), "forgetting": str(max(after_a, *prior) - final)}


def mastery(curve, threshold):
    """First observed crossing. Keep all observed exposure and work on censoring."""
    require(curve and 0 < threshold <= 1, "invalid mastery threshold")
    last = -1
    work = 0
    hit = None
    for trials, cost, accuracy in curve:
        integer(trials, last + 1)
        integer(cost, work)
        require(0 <= accuracy <= 1, "invalid mastery accuracy")
        if accuracy >= threshold and hit is None:
            hit = (trials, cost)
        last, work = trials, cost
    return {
        "censored": hit is None,
        "trials": None if hit is None else hit[0],
        "work_to_mastery": None if hit is None else hit[1],
        "observed_trials": last,
        "observed_work": work,
    }


def _initial(parent, arm):
    model = {
        "growing": "developmental",
        "shuffled": "developmental",
        "frozen": "frozen6",
        "inherited_frozen": "frozen6",
    }.get(arm, "static6")
    state = initial(parent["founder"], model)
    if arm == "frozen_start":
        state = initial(parent["founder"], "developmental")
        state["arm"] = "frozen6"
    if arm in ("inherited", "inherited_frozen"):
        for new, old in zip(state["units"], parent["units"], strict=True):
            require(new["id"] == old["id"], "incompatible inherited unit")
            new["weight"] = old["weight"]
    return state


def _teach(states, arms, block, data, worker, start=0, stop=64):
    cues = [recall(x) for x in data[block]]
    targets = labels(block, data[block])
    perm = sorted(range(len(targets)), key=lambda i: _key("shuffle", block, i))
    shuffled = [targets[i] for i in perm]
    jobs = []
    for s, arm in zip(states, arms, strict=True):
        feedback = shuffled if arm == "shuffled" else targets
        jobs.append({"state": s, "cues": cues[start:stop], "feedback": feedback[start:stop]})
    return [r["state"] for r in execute(jobs, worker)]


def _probe(states, data, worker):
    cues = [recall(x) for block in ("test_A", "test_B") for x in data[block]]
    jobs = [{"state": s, "cues": cues} for s in states]
    results = execute(jobs, worker)
    scores = []
    for state, r in zip(states, results, strict=True):
        require(r["state"] == state, "learning during evaluation")
        row = {}
        offset = 0
        for block in ("test_A", "test_B"):
            cases = data[block]
            actions = r["actions"][offset : offset + len(cases)]
            offset += len(cases)
            expected = labels(block, cases)
            correct = [int(x == y) for x, y in zip(actions, expected, strict=True)]
            row[block[-1]] = {
                "correct": sum(correct),
                "n": len(cases),
                "by_delay": {
                    str(d): sum(c for c, x in zip(correct, cases, strict=True) if len(x) == d + 1)
                    for d in DESIGN["test_delays"]
                },
                "actions": "".join("+" if a == 1 else "-" for a in actions),
            }
        scores.append(row)
    return scores


def _score(scores, stage, task):
    r = scores[stage][task]
    return Fraction(r["correct"], r["n"])


def _metrics(states, scores):
    stages = ["A64", "B16", "B32", "B48", "B64"]
    a = [_score(scores, k, "A") for k in stages]
    b = [_score(scores, k, "B") for k in stages]
    costs = [states[k]["work"] - states["A64"]["work"] for k in stages]
    prior = [_score(scores, k, "A") for k in ("initial", "A16", "A32", "A48")]
    return {
        "retention": retention(a[0], prior + a[:-1], a[-1]),
        "mastery": mastery(
            [(16 * i, cost, p) for i, (cost, p) in enumerate(zip(costs, b, strict=True))],
            Fraction(DESIGN["threshold"]),
        ),
        "transfer": str(b[-1] - _score(scores, "fresh_B", "B")),
        "lesion_change": str(_score(scores, "lesion", "B") - b[-1]),
        "repair_minus_sham": {
            k: str(_score(scores, "repair_" + k, "B") - _score(scores, "sham_" + k, "B"))
            for k in ("exposure", "work")
        },
    }


def summarize(rows):
    result = {}
    for arm in DESIGN["arms"]:
        group = [r for r in rows if r["arm"] == arm]
        require([r["founder"] for r in group] == DESIGN["founders"], "incomplete cohort")
        failed = [r["metrics"]["mastery"] for r in group if r["metrics"]["mastery"]["censored"]]
        result[arm] = {
            "founders": len(group),
            "censored": len(failed),
            "censored_trials": sum(r["observed_trials"] for r in failed),
            "censored_work": sum(r["observed_work"] for r in failed),
            "mean_transfer": str(
                sum(Fraction(r["metrics"]["transfer"]) for r in group) / len(group)
            ),
            "mean_retention_change": str(
                sum(Fraction(r["metrics"]["retention"]["change"]) for r in group) / len(group)
            ),
            "mean_B_accuracy": str(
                sum(_score(r["scores"], "B64", "B") for r in group) / len(group)
            ),
        }
    return result


def evaluate(worker=None):
    data = deck()
    parents = _teach(
        [initial(f, "static6") for f in DESIGN["founders"]],
        ["static"] * len(DESIGN["founders"]),
        "parent_A",
        data,
        worker,
    )
    cohort = [(p, arm) for p in parents for arm in DESIGN["arms"]]
    arms = [arm for _, arm in cohort]
    base = [_initial(p, arm) for p, arm in cohort]
    states = {"initial": base}
    current = base
    stride = DESIGN["probe_every"]
    for task in ("A", "B"):
        for end in range(stride, 65, stride):
            current = _teach(current, arms, "train_" + task, data, worker, end - stride, end)
            states[task + str(end)] = current
    states["fresh_B"] = _teach(base, arms, "train_B", data, worker)
    states["lesion"] = [lesion(s) for s in current]
    for label, start in (("repair", states["lesion"]), ("sham", current)):
        states[label + "_exposure"] = _teach(start, arms, "repair_B", data, worker, 0, 32)
        # Match active unit presentations within each damaged/intact pair.
        matched = [None] * len(arms)
        for width, exposure in ((6, (30, 25)), (4, (32, 24))):
            ids = [i for i, s in enumerate(current) if len(s["units"]) == width]
            batch = _teach(
                [start[i] for i in ids],
                [arms[i] for i in ids],
                "repair_B",
                data,
                worker,
                0,
                exposure[int(label == "sham")],
            )
            for i, result in zip(ids, batch, strict=True):
                matched[i] = result
        states[label + "_work"] = matched
    require(
        all(
            a["work"] == b["work"]
            for a, b in zip(states["repair_work"], states["sham_work"], strict=True)
        ),
        "unequal repair work",
    )
    # Recompute a serialized training suffix. Replay never adds a founder.

    replay = _teach(json.loads(json.dumps(states["A64"])), arms, "train_B", data, worker)
    require(replay == current, "training replay diverged")
    probes = {stage: _probe(batch, data, worker) for stage, batch in states.items()}
    rows = []
    for i, (parent, arm) in enumerate(cohort):
        trajectory = {key: batch[i] for key, batch in states.items()}
        scores = {key: batch[i] for key, batch in probes.items()}
        rows.append(
            {
                "founder": parent["founder"],
                "arm": arm,
                "scores": scores,
                "states": trajectory,
                "metrics": _metrics(trajectory, scores),
            }
        )
    by_id = {(r["founder"], r["arm"]): r["scores"] for r in rows}
    contrasts = []
    for f in DESIGN["founders"]:
        for exposed, control in (("inherited", "static"), ("inherited_frozen", "frozen")):
            differences = {
                k: str(_score(by_id[f, exposed], k, t) - _score(by_id[f, control], k, t))
                for k, t in (
                    ("initial", "A"),
                    ("A64", "A"),
                    ("B64", "B"),
                    ("lesion", "B"),
                    ("repair_work", "B"),
                )
            }
            contrasts.append(
                {"founder": f, "exposed": exposed, "control": control, "differences": differences}
            )
    return {
        "summary": summarize(rows),
        "contrasts": contrasts,
        "design": deepcopy(DESIGN),
        "splits": data,
        "parents": parents,
        "rows": rows,
        "replay_sha256": digest(replay),
    }


def verify(report):
    require(digest(report) == digest(evaluate()), "delayed cue replay mismatch")
