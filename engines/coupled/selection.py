"""EVO03. Matched reproduction from one settled population snapshot."""

import json
from copy import deepcopy
from fractions import Fraction

from runtime.event_rng import Stream
from runtime.plan import MIB, digest, integer, read, require, unique

from . import agents, genomes


def lottery(ids, seed, tick):
    """Unbiased permutation shared by the null and explicit rank ties."""
    stream = Stream(seed, "agent.selection", "simulation")
    order = sorted(ids)
    draws = []
    for i in range(len(order) - 1, 0, -1):
        j = stream.bounded(tick, "lottery", i, i + 1)
        draws.append({"bound": i + 1, "index": j})
        order[i], order[j] = order[j], order[i]
    return order, draws


def _settle(state, phase):
    require(
        isinstance(phase, dict)
        and isinstance(phase.get("actions"), list)
        and all(isinstance(action, dict) and "birth" not in action for action in phase["actions"]),
        "resource phase cannot reproduce",
    )
    return agents.advance(state, phase)


def _birth_phase(state, chosen, policy):
    actions = [
        {"agent": k, "birth": policy["grant"], "variation": policy["variation"]}
        for k in sorted(chosen)
    ]
    phase = {"actions": actions}
    if state["activation"] == "asynchronous":
        phase["order"] = sorted(agents.roster(state["agents"]))
    return phase


def _branch(state, chosen, policy):
    updated, receipt = agents.advance(state, _birth_phase(state, chosen, policy))
    born = {b["parent"]: b["child"] for b in receipt["births"]}
    failures = {
        a["parent"]: a["variation"]["rejected"]
        for a in receipt.get("conceptions", [])
        if "rejected" in a["variation"]
    }
    require(
        set(chosen) == born.keys() | failures.keys() and not born.keys() & failures.keys(),
        "unaccounted attempt",
    )
    return (
        {
            "selected": sorted(chosen),
            "attempts": len(chosen),
            "viable": len(born),
            "rejected": len(failures),
            "checkpoint": agents.snapshot(updated),
            "receipt": receipt,
        },
        born,
        failures,
    )


def compare(state, phase, policy):
    """The ecological reserve determines the attempt count before any mutation draws."""
    require(
        isinstance(policy, dict)
        and policy.keys() == {"seed", "reserve", "grant", "scores", "variation"},
        "invalid selection policy",
    )
    integer(policy["seed"], 0)
    units = state["resource"] == "integer"
    grant = agents.amount(policy["grant"], units)
    reserve = agents.amount(policy["reserve"], units)
    require(grant > 0, "selection requires positive funding")
    start = agents.roster(state["agents"])
    scores = policy["scores"]
    require(
        start and isinstance(scores, dict) and scores.keys() == start.keys(),
        "scores must cover the opening roster",
    )
    for score in scores.values():
        integer(score, -(2**31))
    settled, exchange = _settle(state, phase)
    survivors = agents.roster(settled["agents"])
    tick = settled["tick"] + 1
    for a in start.values():
        require("genome" in a, "selection requires genome-bearing candidates")
        genomes.validate_policy(a["genome"], policy["variation"], survivors)
    balances = {k: agents.amount(a["store"], units) for k, a in survivors.items()}
    eligible = sorted(k for k, v in balances.items() if v >= grant)
    ecological = [k for k in eligible if balances[k] - grant >= reserve]
    slots = len(ecological)
    order, draws = lottery(eligible, policy["seed"], tick)
    ranked = sorted(order, key=lambda k: -scores[k])
    choices = {"ecological": ecological, "explicit": ranked[:slots], "null": order[:slots]}
    rows = {}
    for k in sorted(start):
        rows[k] = {
            "opening": start[k]["store"],
            "settled": survivors[k]["store"] if k in survivors else None,
            "eligibility": "dead"
            if k not in survivors
            else "funded"
            if k in eligible
            else "unfunded",
            "outcomes": {},
        }
    arms = {}
    for label, chosen in choices.items():
        arm, born, failures = _branch(settled, chosen, policy)
        arm["pressure"] = {
            "ecological": "local_reserve",
            "explicit": "external_rank",
            "null": "uniform_without_replacement",
        }[label]
        arms[label] = arm
        for k, row in rows.items():
            if k not in eligible:
                status = row["eligibility"]
                probability = Fraction(0)
            else:
                if label == "null":
                    probability = Fraction(slots, len(eligible))
                elif label == "explicit":
                    ahead = sum(scores[j] > scores[k] for j in eligible)
                    tied = sum(scores[j] == scores[k] for j in eligible)
                    probability = Fraction(max(0, min(tied, slots - ahead)), tied)
                else:
                    probability = Fraction(int(k in ecological))
                status = {
                    "ecological": "below_reserve",
                    "explicit": "below_cut",
                    "null": "not_drawn",
                }[label]
                if k in born:
                    status = "born"
                elif k in failures:
                    status = "rejected"
            row["outcomes"][label] = {
                "status": status,
                "inclusion": str(probability),
                "child": born.get(k),
                "reason": failures.get(k),
            }
    return {
        "schema": "biosphere.selection.v1",
        "tick": tick,
        "policy": deepcopy(policy),
        "resource_phase": exchange,
        "boundary": agents.snapshot(settled),
        "opening": len(start),
        "eligible": len(eligible),
        "slots": slots,
        "lottery": {"draws": draws, "order": order},
        "rank": ranked,
        "candidates": rows,
        "arms": arms,
    }


def verify(state, phase, policy, report):
    require(digest(report) == digest(compare(state, phase, policy)), "selection replay mismatch")
    boundary = agents.restore(report["boundary"])
    for arm in report["arms"].values():
        phase = _birth_phase(boundary, arm["selected"], policy)
        if arm["attempts"]:
            require(
                agents.replay_inheritance(boundary, phase, arm["receipt"])
                == agents.restore(arm["checkpoint"]),
                "selection offspring mismatch",
            )


def run(source, previous=None):
    doc = json.loads(read(source), object_pairs_hook=unique)
    require(
        isinstance(doc, dict)
        and doc.keys() == ({"phase", "policy"} if previous else {"initial", "phase", "policy"}),
        "expected selection comparison",
    )
    state = (
        agents.restore(json.loads(read(previous), object_pairs_hook=unique)["checkpoint"])
        if previous
        else agents.initial(doc["initial"])
    )
    report = compare(state, doc["phase"], doc["policy"])
    require(len(json.dumps(report, indent=2)) + 1 <= 4 * MIB, "selection report exceeds 4 MiB")
    return report
