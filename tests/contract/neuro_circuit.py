"""Installed point-circuit contract, including independent analytic checks."""

import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def call(doc, previous=None, reject=None, backend=None):
    path = tmp / "input.json"
    path.write_text(json.dumps(doc))
    args = [cli, "substrate", path]
    if previous is not None:
        saved = tmp / "state.json"
        saved.write_text(json.dumps(previous))
        args.append(saved)
    if backend:
        args.extend(["--backend", backend])
    p = subprocess.run(args, capture_output=True, text=True, timeout=20, check=False)
    if reject:
        assert p.returncode == 2 and reject in p.stderr and not p.stdout, p.stderr
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def changed(path, value):
    out = deepcopy(doc)
    node = out
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return out


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    examples = tmp / "share/biosphere/examples"
    legacy = json.loads((examples / "sparse-neural.json").read_bytes())
    original = call(legacy)
    first = call(dict(legacy, steps=legacy["steps"][:1]))
    last = call({"kind": "neural", "steps": legacy["steps"][1:]}, first)
    assert (
        original["activity"]
        == first["activity"] + last["activity"]
        == [[0, 0.5], [-0.5, 0]]
    )
    assert original["checkpoint"] == last["checkpoint"]
    assert (
        original["checkpoint"]["sha256"]
        == "c05c910a3a85bd8a074ea84c59e65dfbbaa2e603fd8ea17f3a639011f3e99667"
    )

    doc = json.loads((examples / "neuro-lif.json").read_bytes())
    full = call(doc)
    assert full["placement"] == {"backend": "cpu", "role": "reference"}
    assert full["phase"] == "post_commit"
    (spike,) = full["emissions"]
    assert spike["cell"] == 0 and spike["emission_us"] == 1110 * 25
    assert abs(spike["crossing_us"] - 20000 * math.log(4)) < 1e-7
    event = {"arrival_us": 28750, "contact": 10, "generation": 1}
    assert full["arrivals"] == [event]
    assert len(full["frames"]) == 1600
    for i, frame in enumerate(full["frames"], 1):
        t = i * 25
        assert frame["time_us"] == t
        v, receiver = frame["voltage_mV"]
        if 27750 <= t <= 29750:
            assert v == -65
        else:
            elapsed = t if t < 27750 else t - 29750
            assert abs(v - (-45 - 20 * math.exp(-elapsed / 20000))) < 1e-10
        if t <= 28750:
            assert receiver == -65
        else:
            assert receiver > -65
    charge = math.fsum(frame["injected_fC"][1] for frame in full["frames"])
    assert abs(charge - 240 * (1 - math.exp(-11250 / 3000))) < 1e-10

    for at in (0, 27725, 27750, 28000, 28750, 28775, 29750, 40000):
        prefix = call(dict(doc, until_us=at))
        state = prefix["checkpoint"]["body"]
        assert state["pending"] == ([event] if 27750 <= at <= 28750 else [])
        suffix = call(doc, prefix)
        assert suffix["checkpoint"] == full["checkpoint"]
        for key in ("frames", "arrivals", "emissions"):
            assert prefix[key] + suffix[key] == full[key]
    pending = call(dict(doc, until_us=28000))
    unobserved = call(changed(["observer", "cells"], []), pending)
    assert not unobserved["frames"] and unobserved["checkpoint"] == full["checkpoint"]
    damaged = deepcopy(pending)
    damaged["checkpoint"]["body"]["pending"][0]["generation"] = 2
    call(doc, damaged, reject="digest")
    call(changed(["contacts", 0, "generation"], 2), pending, reject="matching circuit")
    call(doc, backend="metal", reject="request")

    for path, value, error in [
        (["population", "leak"], [10, "pA"], "nS"),
        (["population", "capacitance"], [0, "pF"], "positive"),
        (["population", "reset"], [-49, "mV"], "threshold"),
        (["population", "refractory_us"], 5, "integer"),
        (["precision"], "fp32", "fp64"),
        (["voltage_frame"], "relative", "absolute"),
        (["pulses", 0, "target", 1], 2, "generation"),
        (["contacts", 0, "to", 0], 8, "id"),
        (["contacts", 0, "from", 2], 257, "integer"),
        (["observer", "cells", 1, 1], 2, "generation"),
        (["contacts", 0, "delay_us"], 0, "integer"),
        (["contacts", 0, "delay_us"], 26, "multiple"),
        (["clock", "quantum_us"], 2, "multiple"),
        (["clock", "interval_us"], True, "integer"),
        (["until_us"], 40001, "integer"),
        (["pulses"], doc["pulses"] * 2, "unique"),
        (["population", "typo"], 0, "unknown"),
        (["pulses", 0, "current"], [0.2, "uS"], "pA"),
    ]:
        call(changed(path, value), reject=error)

    converted = changed(["population", "leak"], [0.01, "µS"])
    converted["population"].update(initial=[-0.065, "V"], capacitance=[0.2, "nF"])
    converted["pulses"][0]["current"] = [0.2, "nA"]
    assert call(converted) == full

    silent = changed(["pulses", 0, "current"], [150, "pA"])
    silent["clock"]["horizon_us"] = silent["until_us"] = silent["pulses"][0][
        "end_us"
    ] = 1000000
    silent["observer"]["cells"] = []
    assert not call(silent)["emissions"]

    passive = deepcopy(doc)
    pop = passive["population"]
    for key in ("reset", "threshold", "refractory_us", "spike_bin"):
        del pop[key]
    pop.update(model="passive.rc.v1", leak=[0, "nS"])
    passive.update(contacts=[], until_us=75)
    passive["pulses"][0].update(start_us=12, end_us=41)
    ramp = call(passive)
    for frame, active in zip(ramp["frames"], [13, 29, 29], strict=True):
        assert abs(frame["voltage_mV"][0] - (-65 + active / 1000)) < 1e-12
    pop["leak"] = [10, "nS"]
    final = call(passive)["frames"][-1]["voltage_mV"][0]
    assert (
        abs(final - (-65 + 20 * (1 - math.exp(-29 / 20000)) * math.exp(-34 / 20000)))
        < 1e-12
    )

    paired = deepcopy(doc)
    paired["contacts"].append(dict(paired["contacts"][0], id=5))
    both = call(paired)
    assert both["arrivals"] == [dict(event, contact=5), event]
    paired["contacts"].reverse()
    assert call(paired) == both

    command = dict(event, boundary_us=28000, action="suppress_delivery")
    control = call(doc, pending)
    sham = call(dict(doc, branch=dict(command, action="sham")), pending)
    masked = call(dict(doc, branch=command), pending)
    for key in ("frames", "emissions", "arrivals", "dropped"):
        assert control[key] == sham[key]
    assert masked["checkpoint"]["body"]["journal"] == [command]
    assert masked["dropped"] == [dict(event, reason="suppress_delivery")]
    assert not masked["arrivals"]
    for a, b in zip(control["frames"], masked["frames"], strict=True):
        assert a["voltage_mV"][0] == b["voltage_mV"][0]
        assert b["voltage_mV"][1] == -65
        assert (a == b) == (a["time_us"] <= 28750)
    for boundary in (28000, 28750, 28775):
        cut = call(dict(doc, branch=command, until_us=boundary), pending)
        after = call(doc, cut)
        assert cut["dropped"] + after["dropped"] == masked["dropped"]
        assert after["checkpoint"] == masked["checkpoint"]
        call(dict(doc, branch=command), cut, reject="resume boundary")
    for delta, error in [
        ({"boundary_us": 27750}, "resume boundary"),
        ({"generation": 2}, "generation"),
        ({"arrival_us": 28775}, "pending"),
        ({"action": "delete"}, "action"),
    ]:
        call(dict(doc, branch=command | delta), pending, reject=error)

    pair_cut = call(dict(paired, until_us=28000))
    selected = call(dict(paired, branch=command), pair_cut)
    assert selected["arrivals"] == [dict(event, contact=5)]
    assert selected["frames"] == control["frames"]

    unrelated = deepcopy(doc)
    unrelated["pulses"].append(
        dict(doc["pulses"][0], id=2, target=[7, 1, 1], start_us=30001, end_us=30012)
    )
    assert call(unrelated)["frames"] == full["frames"]

    # Exactly at a boundary, including the zero-conductance limit.
    linear = changed(["population", "leak"], [0, "nS"])
    linear["population"]["threshold"] = [-64, "mV"]
    linear["pulses"][0]["current"] = [8000, "pA"]
    linear["until_us"] = 25
    assert call(linear)["emissions"] == [
        {"cell": 0, "crossing_us": 25, "emission_us": 25}
    ]

    if len(sys.argv) == 3:
        # Optional compact evidence. Never publish the temporary installation or full traces.
        import hashlib

        def trace_hash(result):
            return hashlib.sha256(
                json.dumps(result["frames"], sort_keys=True).encode()
            ).hexdigest()

        evidence = {
            "operation": doc["kind"],
            "implementation": "CPU FP64",
            "fixture_sha256": hashlib.sha256(
                (examples / "neuro-lif.json").read_bytes()
            ).hexdigest(),
            "legacy_checkpoint": original["checkpoint"]["sha256"],
            "spike": spike,
            "receiver_charge_fC": charge,
            "pending": pending["checkpoint"]["body"]["pending"],
            "resume_us": 28000,
            "branches": {
                name: {
                    "trace_sha256": trace_hash(result),
                    "arrivals": result["arrivals"],
                    "dropped": result["dropped"],
                    "final_receiver_mV": result["frames"][-1]["voltage_mV"][1],
                }
                for name, result in (
                    ("control", control),
                    ("sham", sham),
                    ("suppressed", masked),
                )
            },
        }
        with Path(sys.argv[2]).open("x") as output:
            json.dump(evidence, output, indent=2)
            output.write("\n")
