"""E09-v1 split generation and independent integer oracle."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

PROFILE = (Path(__file__).resolve().parents[2] / "examples/neural-e09.json").read_bytes()
if (
    sha256(PROFILE).hexdigest()
    != "6b680f32987d628060ed4763c0086c30f8d2f473671cbc83c0d8b2a9ca4e5258"
):
    raise ValueError("changed E09-v1 design")
CFG = json.loads(PROFILE)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def word(domain, index):
    return sha256(f"E09-v1/{domain}/{index}".encode()).digest()


def ordered(domain, count):
    return sorted(range(count), key=lambda i: word(domain, i))


def split():
    noise = [ordered(f"noise/{i}", 128) for i in range(32)]
    result = {}
    block = 0
    for name, count in CFG["blocks"].items():
        result[name] = []
        for _ in range(count):
            for pattern in ordered(f"order/{block}", 32):
                result[name].append(pattern | noise[pattern][block] << 5)
            block += 1
    cues = [x for part in result.values() for x in part]
    require(len(cues) == len(set(cues)) == 672, "overlapping or incomplete splits")
    return result


def targets(cues, task):
    return [1 if sum((x >> bit) & 1 for bit in CFG["tasks"][task]) >= 2 else -1 for x in cues]


def initial(founder, arm):
    n = 6 if arm in ("static6", "frozen6") else 4
    weights = [1 if word(f"weight/{founder}", i)[-1] & 1 else -1 for i in range(12)]
    return {
        "founder": founder,
        "arm": arm,
        "episode": 0,
        "work": 0,
        "next": n,
        "initial": weights,
        "sensors": ordered(f"sensors/{founder}", 12),
        "prune": ordered(f"prune/{founder}", 8),
        "units": [{"id": i, "weight": weights[i], "usage": 0} for i in range(n)],
    }


def lesion(state):
    child = deepcopy(state)
    removed = min(child["units"], key=lambda u: (-abs(u["weight"]), u["id"]))
    child["units"].remove(removed)
    return child


def oracle(job):
    # Collapse the exact 4 -> 2 -> 1 recurrent sequence to a signed feature.
    s = deepcopy(job["state"])
    active = {u["id"]: u for u in s["units"]}
    actions = []
    for k, cue in enumerate(job["cues"]):
        signs = {i: 2 * ((cue >> s["sensors"][i]) & 1) - 1 for i in active}
        predicted = 1 if sum(signs[i] * u["weight"] for i, u in active.items()) >= 0 else -1
        actions.append(predicted)
        if "feedback" not in job:
            continue
        s["episode"] += 1
        s["work"] += len(active)
        if s["arm"] == "frozen6":
            continue
        error = (job["feedback"][k] - predicted) // 2
        for i, u in active.items():
            u["usage"] += abs(u["weight"])
            bound = CFG["weight_bound"]
            u["weight"] = min(bound, max(-bound, u["weight"] + error * signs[i]))
        if s["arm"] in ("developmental", "random_prune"):
            if s["episode"] in CFG["grow_after"]:
                for i in range(s["next"], s["next"] + 2):
                    active[i] = {"id": i, "weight": s["initial"][i], "usage": 0}
                s["next"] += 2
            if s["episode"] == CFG["prune_after"]:
                order = (
                    sorted(active, key=lambda i: (active[i]["usage"], i))
                    if s["arm"] == "developmental"
                    else s["prune"]
                )
                for i in order[:2]:
                    del active[i]
    s["units"] = list(active.values())
    return {"state": s, "actions": actions}
