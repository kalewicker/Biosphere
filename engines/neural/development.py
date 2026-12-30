"""EVO09. Matched developmental exposures with a shared foraging ring."""

from copy import deepcopy
from fractions import Fraction

from runtime.plan import digest, encode, require

from .model import CFG, initial, lesion, split, targets
from .study import execute

FOUNDERS = CFG["founders"]
N = len(FOUNDERS)
ARMS = ("isolated", "recorded", "interactive")
DESIGN = {
    "version": "biosphere.development.v1",
    "founders": FOUNDERS,
    "arms": list(ARMS),
    "training": 128,
    "lesion_trials": 16,
    "release_trials": 16,
    "sensor_bits": 12,
    "capacity": 5,
}


def curriculum():
    # Reserve the complete E09 deck, including repair and both held-out batteries.
    deck = split()
    spare = set(range(4096)).difference(*deck.values())
    banks = {}
    for task in ("A", "B"):
        for direction in (-1, 1):
            bank = [c for c in spare if targets([c], task)[0] == direction]
            banks[task, direction] = sorted(
                bank, key=lambda c: digest([DESIGN["version"], task, c])
            )
    # Never reuse a word across tasks. Each tick has one word per patch and sign.
    used = set()
    rows = []
    for tick in range(DESIGN["training"]):
        task = "A" if tick < 64 else "B"
        row = []
        for _ in range(N):
            pair = []
            for sign in (-1, 1):
                bank = banks[task, sign]
                while bank and bank[-1] in used:
                    bank.pop()
                require(bank, "exhausted cue bank")
                pair.append(bank.pop())
                used.add(pair[-1])
            row.append(pair)
        rows.append(row)
    return rows, deck


def sense(stocks, positions, row):
    """The current task decodes the direction of the richer adjacent patch."""
    return [row[p][int(stocks[(p + 1) % N] >= stocks[p - 1])] for p in positions]


def move(stocks, positions, actions, tick):
    destinations = [(p + a) % N for p, a in zip(positions, actions, strict=True)]
    demand = [destinations.count(i) for i in range(N)]
    eaten = [min(s, d) for s, d in zip(stocks, demand, strict=True)]
    remaining = [s - e for s, e in zip(stocks, eaten, strict=True)]
    supply = [
        min(DESIGN["capacity"] - s, int((i + tick) % 3 == 0) * 2) for i, s in enumerate(remaining)
    ]
    after = [s + r for s, r in zip(remaining, supply, strict=True)]
    require(sum(stocks) + sum(supply) == sum(eaten) + sum(after), "patch imbalance")
    return {
        "positions": destinations,
        "demand": demand,
        "eaten": eaten,
        "supply": supply,
        "stocks": after,
    }


def teach(state, cues, feedback):
    return {"state": state, "cues": cues, "feedback": feedback}


def task_at(tick):
    return "A" if tick < 64 else "B"


def interact(starts, rows, worker):
    positions = list(range(N))
    stocks = [1 + (3 * i) % 5 for i in positions]
    states = starts
    frames = []
    for tick, row in enumerate(rows):
        cues = sense(stocks, positions, row)
        labels = targets(cues, task_at(tick))
        jobs = [teach(s, [c], [y]) for s, c, y in zip(states, cues, labels, strict=True)]
        answers = execute(jobs, worker)
        actions = [a["actions"][0] for a in answers]
        states = [a["state"] for a in answers]
        result = move(stocks, positions, actions, tick)
        frames.append(
            {
                "tick": tick,
                "opening": stocks,
                "locations": positions,
                "cues": cues,
                "labels": labels,
                "actions": actions,
                "settlement": result,
            }
        )
        positions, stocks = result["positions"], result["stocks"]
    return frames, states


def contingency(frames, rows):
    # One-step actuator intervention. The recorded input stream remains immutable.
    witnesses = []
    for tick, frame in enumerate(frames[:-1]):
        original = frames[tick + 1]["cues"]
        for i in range(N):
            actions = frame["actions"].copy()
            actions[i] *= -1
            changed = move(frame["opening"], frame["locations"], actions, tick)
            next_cues = sense(changed["stocks"], changed["positions"], rows[tick + 1])
            require(next_cues[i] != original[i], "ineffective movement intervention")
            witnesses.append(
                {
                    "tick": tick,
                    "founder": FOUNDERS[i],
                    "forced": actions[i],
                    "interactive_next": next_cues[i],
                    "peer_changes": [
                        FOUNDERS[j] for j in range(N) if j != i and next_cues[j] != original[j]
                    ],
                    "recorded_next": original[(i + 1) % N],
                }
            )
    return witnesses


def train(starts, rows, worker):
    frames, live = interact(starts, rows, worker)
    tapes = [[f["cues"][i] for f in frames] for i in range(N)]
    # Independent, balanced generated lessons with no world state or action feedback.
    generated = [[row[i][(tick + i) % 2] for tick, row in enumerate(rows)] for i in range(N)]
    jobs = []
    for arm in ARMS:
        for i, start in enumerate(starts):
            cues = {
                "isolated": generated[i],
                "recorded": tapes[(i + 1) % N],
                "interactive": tapes[i],
            }[arm]
            jobs.append(teach(start, cues, targets(cues[:64], "A") + targets(cues[64:], "B")))
    answers = execute(jobs, worker)
    for i, answer in enumerate(answers[-N:]):
        require(
            answer["state"] == live[i] and answer["actions"] == [f["actions"][i] for f in frames],
            "own tape replay mismatch",
        )
    records = []
    for index, (job, answer) in enumerate(zip(jobs, answers, strict=True)):
        arm = ARMS[index // N]
        i = index % N
        state = answer["state"]
        records.append(
            {
                "arm": arm,
                "founder": FOUNDERS[i],
                "initial_sha256": digest(job["state"]),
                "source": None if arm == "isolated" else FOUNDERS[(i + int(arm == "recorded")) % N],
                "cues": job["cues"],
                "feedback": job["feedback"],
                "actions": answer["actions"],
                "trained": live[i] if arm == "interactive" else state,
                "budget": {
                    "sensor_bits": 12 * len(job["cues"]),
                    "actions": len(answer["actions"]),
                    "feedback": len(job["feedback"]),
                    "unit_presentations": state["work"],
                },
            }
        )
    require(len({digest(r["budget"]) for r in records}) == 1, "exposure mismatch")
    return frames, records


def repair(records, deck, worker):
    intact = [r.pop("trained") for r in records]
    masked = [lesion(s) for s in intact]
    cut = DESIGN["lesion_trials"]
    cues = deck["repair_B"]
    labels = targets(cues, "B")

    def phase(states, a, b):
        return [
            x["state"] for x in execute([teach(s, cues[a:b], labels[a:b]) for s in states], worker)
        ]

    adapted = phase(masked + intact, 0, cut)
    n = len(records)
    released = deepcopy(adapted[:n])
    for r, s, m, u in zip(records, intact, masked, released, strict=True):
        (removed,) = [x for x in s["units"] if x not in m["units"]]
        r["masked_id"] = removed["id"]
        u["units"].append(deepcopy(removed))
        u["units"].sort(key=lambda x: x["id"])
    final = phase(released + adapted[n:], cut, len(cues))
    return {
        "trained": intact,
        "masked": masked,
        "adapted": adapted[:n],
        "released": released,
        "recovered": final[:n],
        "sham_mid": adapted[n:],
        "sham_final": final[n:],
    }


def evaluate(worker=None):
    rows, deck = curriculum()
    starts = [initial(f, "developmental") for f in FOUNDERS]
    frames, records = train(starts, rows, worker)
    stages = repair(records, deck, worker)
    # Freeze every branch before constructing a probe job. Neither probe supplies feedback.
    battery = {task: deck["test_" + task] for task in ("A", "B")}
    probes = [
        {"state": s, "cues": battery["A"] + battery["B"]}
        for states in stages.values()
        for s in states
    ]
    scores = iter(execute(probes, worker))
    total = len(battery["A"])
    truth = {k: targets(v, k) for k, v in battery.items()}
    for stage, states in stages.items():
        for record, state in zip(records, states, strict=True):
            probe = next(scores)
            require(probe["state"] == state, "probe altered learner")
            hits = {
                k: sum(
                    x == y
                    for x, y in zip(
                        probe["actions"][j * total : (j + 1) * total], truth[k], strict=True
                    )
                )
                for j, k in enumerate(battery)
            }
            record.setdefault("stages", {})[stage] = {
                "hits": hits,
                "state": state,
                "probe_work": len(state["units"]) * 2 * total,
            }
    for r in records:
        stages_for_run = r["stages"]
        budget = r["budget"]
        budget["probe_work"] = sum(stage["probe_work"] for stage in stages_for_run.values())
        for branch in ("recovered", "sham_final"):
            end = stages_for_run[branch]["state"]
            budget[branch + "_additional_work"] = end["work"] - budget["unit_presentations"]
            budget[branch + "_additional_trials"] = end["episode"] - budget["actions"]
        budget["total_work"] = (
            budget["unit_presentations"]
            + budget["probe_work"]
            + budget["recovered_additional_work"]
            + budget["sham_final_additional_work"]
        )
    require(len({digest(r["budget"]) for r in records}) == 1, "unequal evaluation work")
    means = {}
    for arm in ARMS:
        group = [r for r in records if r["arm"] == arm]
        means[arm] = {
            stage: {
                k: str(Fraction(sum(r["stages"][stage]["hits"][k] for r in group), N * total))
                for k in battery
            }
            for stage in stages
        }
    contrasts = {}
    for left, right in (("interactive", "recorded"), ("interactive", "isolated")):
        contrasts[left + "_minus_" + right] = {
            stage: {
                k: str(Fraction(means[left][stage][k]) - Fraction(means[right][stage][k]))
                for k in battery
            }
            for stage in stages
        }
    for arm in ARMS:
        contrasts[arm + "_recovery_minus_sham"] = {
            k: str(Fraction(means[arm]["recovered"][k]) - Fraction(means[arm]["sham_final"][k]))
            for k in battery
        }
    return {
        "design": DESIGN,
        "initial": starts,
        "frames": frames,
        "interventions": contingency(frames, rows),
        "repair": deck["repair_B"],
        "battery": battery,
        "records": records,
        "accuracy": means,
        "contrasts": contrasts,
    }


def verify(report):
    require(encode(report) == encode(evaluate()), "development replay mismatch")
