"""Independent point learning oracles, stable contact identity and branch replay."""

import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

backend = sys.argv[2]
assert backend in ("cpu", "metal")
tol = 5e-5 if backend == "metal" else 1e-11


def run(config, previous=None, *, mode=backend, error=None, storage="private"):
    request = deepcopy(config)
    src = tmp / "request.json"
    args = [cli, "substrate", src]
    if previous is not None:
        saved = tmp / "prior.json"
        saved.write_text(json.dumps(previous))
        args.append(saved)
    if mode != "cpu":
        request["precision"] = "fp32"
        if mode == "metal":
            request["metal_batch"] = {"ticks": 37, "storage": storage}
        args.extend(["--backend", "metal"])
    src.write_text(json.dumps(request))
    p = subprocess.run(args, capture_output=True, text=True, check=False, timeout=45)
    if error:
        assert p.returncode == 2 and not p.stdout and error in p.stderr, p.stderr
        return None
    assert p.returncode == 0, p.stderr
    result = json.loads(p.stdout)
    place = result["placement"]
    if mode == "metal":
        assert place["backend"] == "metal" and place["role"] == "resident"
        assert place["plasticity_bytes"] > 0 and not place["fallback"]
        assert (
            place["dispatches"] == 2 * (request["until_us"] - result["start_us"]) // 25
        )
    elif mode == "cpu":
        assert place["backend"] == "cpu"
    else:
        assert "plasticity" in place["host_operations"]
    return result


def state(result):
    return result["checkpoint"]["body"]


def learned(result):
    return state(result)["learning"][0]


def near(actual, expected, limit=tol):
    assert abs(actual - expected) <= limit, (actual, expected, limit)


def variant(**updates):
    config = deepcopy(doc)
    config["contacts"][0]["plasticity"].update(updates)
    return config


def at(time, value):
    return {"time_us": time, "value": value}


def curve(post, triplet=False, history=False):
    config = deepcopy(doc)
    config["until_us"] = 250
    config["pulses"].pop()
    config["pulses"][1].update(start_us=post - 25, end_us=post)
    if history:
        config["pulses"][0].update(start_us=50, end_us=75)
        config["pulses"].append(dict(config["pulses"][1], id=3, start_us=0, end_us=25))
    rule = config["contacts"][0]["plasticity"]
    for key in ("eligibility_us", "initial_eligibility", "rewards"):
        del rule[key]
    rule["rule"] = "pair.v1"
    if triplet:
        rule.update(rule="triplet.v1", slow_us=2000)
    return config


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "installed"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    fixture = prefix / "share/biosphere/examples/neuro-reward.json"
    doc = json.loads(fixture.read_bytes())
    full = run(doc)
    evidence = {
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "placement": full["placement"],
        "learning_tolerance": tol,
        "pair": {},
        "reward": {},
        "controls": {},
        "interruptions": [],
    }
    assert [(e["cell"], e["emission_us"]) for e in full["emissions"]] == [
        (0, 25),
        (1, 75),
        (0, 20125),
    ]
    assert [e["arrival_us"] for e in full["arrivals"]] == [50, 20150]
    expected = 0.5 + 0.1 * math.exp(-25 / 1000 - 1)
    near(learned(full)["weight"], expected)
    # The second arrival sees the learned gain. The first residual still decays.
    final = 5 * math.exp(-20950 / 1000) + 10 * expected * math.exp(-850 / 1000)
    near(state(full)["current_pA"][0], final, 0.002 if backend == "metal" else 1e-10)
    evidence["second_release_final_pA"] = state(full)["current_pA"][0]
    for t in (25, 50, 75, 100, 20075, 20100, 20150):
        prior = run(dict(doc, until_us=t))
        after = run(doc, prior, storage="shared")
        for name in ("emissions", "frames", "arrivals", "dropped"):
            assert prior[name] + after[name] == full[name], (t, name)
        assert after["checkpoint"] == full["checkpoint"], t
        evidence["interruptions"].append(t)
        if t == 20075:
            near(learned(prior)["weight"], 0.5)
            near(learned(prior)["eligibility"], math.exp(-1.025))
            assert run(doc, prior)["checkpoint"] == after["checkpoint"]
    quiet = variant(initial_eligibility=1, rewards=[at(20000, 1)])
    quiet.update(pulses=[], until_us=20025)
    delayed = run(quiet)
    near(learned(delayed)["weight"], 0.5 + 0.1 / math.e)
    evidence["delayed_increment"] = learned(delayed)["weight"] - 0.5
    for name, rewards, delta in [
        ("none", [], 0),
        ("before", [at(50, 1)], 0),
        ("immediate", [at(75, 1)], 0.1 * math.exp(-0.025)),
        ("delayed", [at(20075, 1)], expected - 0.5),
        ("negative", [at(20075, -1)], 0.5 - expected),
        ("both", [at(75, 1), at(20075, -1)], 0.1 * math.exp(-0.025) * (1 - 1 / math.e)),
    ]:
        value = learned(run(variant(rewards=rewards)))["weight"]
        near(value, 0.5 + delta)
        evidence["reward"][name] = value
    for t, sign in [(25, -1), (50, 0), (75, 1)]:
        trial = run(curve(t))
        assert [e["emission_us"] for e in trial["emissions"] if e["cell"] == 1] == [t]
        value = learned(trial)["weight"]
        near(value, 0.5 + sign * 0.1 * math.exp(-0.025))
        evidence["pair"][str(t - 50)] = value
    pair = learned(run(curve(125, history=True)))["weight"]
    triplet = learned(run(curve(125, triplet=True, history=True)))["weight"]
    near(pair, 0.5 + 0.1 * (math.exp(-0.025) - math.exp(-0.075)))
    near(triplet - pair, 0.1 * math.exp(-0.025 - 0.05))
    evidence["triplet_minus_pair"] = triplet - pair
    # A previous post at 25 us leaves a slow trace. Move pre to 125 us.
    evidence["triplet"] = {}
    for post in (100, 125, 150):
        config = curve(post, triplet=True, history=True)
        config["pulses"][0].update(start_us=75, end_us=100)
        trial = run(config)
        assert [e["emission_us"] for e in trial["emissions"] if e["cell"] == 1] == [
            25,
            post,
        ]
        lag = post - 125
        delta = -math.exp(-0.1)
        if lag < 0:
            delta -= math.exp(lag / 1000)
        if lag > 0:
            delta += math.exp(-lag / 1000) * (1 + math.exp(-(post - 25) / 2000))
        near(learned(trial)["weight"], 0.5 + 0.1 * delta)
        evidence["triplet"][str(lag)] = learned(trial)["weight"]
        pending = run(dict(config, until_us=125))
        assert run(config, pending)["checkpoint"] == trial["checkpoint"]
    clipped = learned(run(variant(high=0.51)))
    near(clipped["weight"], 0.51)
    assert clipped["clips"] == 1
    frozen = variant(
        mask="freeze", weight=0.512345678901, initial_eligibility=0.123456789
    )
    assert learned(run(frozen)) == learned(run(dict(frozen, until_us=25)))
    for mask in ("open", "freeze", "block_expression", "block_induction", "silence"):
        output = run(variant(mask=mask))
        row = learned(output)
        near(row["weight"], expected if mask in ("open", "silence") else 0.5)
        assert (state(output)["current_pA"][0] == 0) == (mask == "silence")
        assert (row["eligibility"] == 0) == (mask in ("freeze", "block_induction"))
        assert row["clips"] == 0
        evidence["controls"][mask] = row
    saved = run(dict(doc, until_us=20075))
    command = {
        "boundary_us": 20075,
        "contact": 10,
        "generation": 1,
        "action": "set_mask",
        "mask": "freeze",
    }
    held = run(dict(doc, branch=command), saved)
    assert learned(held) == learned(saved)
    assert state(held)["journal"] == [command]
    blocked = variant(mask="block_expression")
    collecting = run(dict(blocked, until_us=20075))
    opened = run(dict(blocked, branch=dict(command, mask="open")), collecting)
    near(learned(opened)["weight"], expected)
    seeded = variant(mask="block_induction", initial_eligibility=1)
    near(learned(run(seeded))["weight"], 0.5 + 0.1 * math.exp(-20075 / 20000))
    coincident = variant(initial_eligibility=1, rewards=[at(50, 1)])
    release = run(dict(coincident, until_us=75))
    near(learned(release)["weight"], 0.5 + 0.1 * math.exp(-50 / 20000))
    near(state(release)["current_pA"][0], 5 * math.exp(-0.025))
    prior = run(dict(doc, until_us=25))
    remove = {
        "boundary_us": 25,
        "contact": 10,
        "generation": 1,
        "action": "retire_contact",
    }
    retired = run(dict(doc, branch=remove), prior)
    assert not retired["arrivals"] and not state(retired)["pending"]
    assert state(retired)["journal"] == [dict(remove, cancelled_us=[50])]
    assert state(retired)["current_pA"] == [0] and learned(retired) == learned(prior)
    mid = run(dict(doc, branch=remove, until_us=125), prior)
    assert run(doc, mid)["checkpoint"] == retired["checkpoint"]
    evidence["retirement"] = state(retired)["journal"]
    mixed = deepcopy(doc)
    fixed = dict(mixed["contacts"][0], id=5)
    del fixed["plasticity"]
    mixed["contacts"].append(fixed)
    both = run(dict(mixed, until_us=25))
    assert [e["contact"] for e in state(both)["pending"]] == [5, 10]
    assert state(both)["learning"] == [None, learned(prior)]
    survivor = run(dict(mixed, branch=remove), both)
    assert [(e["contact"], e["arrival_us"]) for e in survivor["arrivals"]] == [
        (5, 50),
        (5, 20150),
    ]
    assert state(survivor)["learning"] == state(both)["learning"]
    assert state(survivor)["current_pA"][1] == 0
    assert state(survivor)["current_pA"][0] > 0
    partial = run(dict(mixed, branch=remove, until_us=125), both)
    mixed["contacts"].reverse()
    assert run(mixed, partial)["checkpoint"] == survivor["checkpoint"]
    evidence["surviving_arrivals"] = survivor["arrivals"]
    run(dict(doc, branch=dict(remove, generation=2)), prior, error="generation")
    run(variant(mask="mute"), error="mask")
    run(variant(low=0.6), error="bounds")
    run(variant(rewards=[at(50, 1), at(50, 2)]), error="integer")
    run(variant(rewards=[at(26, 1)]), error="multiple")
    run(variant(rewards=[at(21000, 1)]), error="integer")
    run(variant(initial_eligibility=True), error="scalar")
    damaged = deepcopy(saved)
    learned(damaged)["eligibility"] = 0
    run(doc, damaged, error="digest")
    run(variant(eta=1), saved, error="matching circuit")
    if backend == "metal":
        for source, target in (("cpu", "metal"), ("metal", "cpu"), ("single", "metal")):
            prefix_run = run(dict(doc, until_us=20075), mode=source)
            resumed = run(doc, prefix_run, mode=target)
            near(learned(resumed)["weight"], expected)
            assert resumed["arrivals"] == full["arrivals"][1:]
    if len(sys.argv) == 4:
        with Path(sys.argv[3]).open("x") as out:
            json.dump(evidence, out, indent=2)
            out.write("\n")
