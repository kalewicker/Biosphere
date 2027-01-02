"""Installed resident scheduler against CPU FP64 and the single-submit Metal reference."""

import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

BOUNDS = {
    "voltage_mV": 0.005,
    "crossing_us": 5,
    "current_pA": 0.002,
    "charge_fC": 0.0001,
}


def run(doc, mode, previous=None, chunk=64, error=None):
    request = deepcopy(doc)
    src = tmp / "input.json"
    args = [cli, "substrate", src]
    if previous is not None:
        saved = tmp / "previous.json"
        saved.write_text(json.dumps(previous))
        args.append(saved)
    if mode != "cpu":
        args += ["--backend", "metal"]
        request["precision"] = "fp32"
        if mode != "single":
            request["metal_batch"] = {"ticks": chunk, "storage": mode}
    src.write_text(json.dumps(request))
    proc = subprocess.run(args, capture_output=True, check=False, text=True, timeout=45)
    if error:
        assert proc.returncode == 2 and not proc.stdout and error in proc.stderr, (
            proc.stderr
        )
        return None
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    place = result["placement"]
    if mode in ("shared", "private"):
        steps = (doc["until_us"] - result["start_us"]) // doc["clock"]["interval_us"]
        assert place["backend"] == "metal" and place["role"] == "resident"
        assert not place["fallback"] and place["storage"] == mode
        assert place["library_sha256"] == library_hash
        assert place["command_buffers"] == 1 + math.ceil(steps / chunk)
        assert (
            place["sample_tile_bytes"]
            == min(steps, chunk) * len(doc["observer"]["cells"]) * 12
        )
        assert place["dispatches"] == (2 if doc["contacts"] else 1) * steps
        assert (place["blits"] > 0) == (mode == "private")
        assert place["reserved"] == place["consumed"] + len(
            result["checkpoint"]["body"]["pending"]
        )
        assert place["consumed"] == len(result["arrivals"]) + len(result["dropped"])
    return result


def compare(cpu, test):
    maxima = dict.fromkeys(BOUNDS, 0.0)

    def measure(key, a, b):
        for x, y in zip(a, b, strict=True):
            assert math.isfinite(x) and math.isfinite(y)
            maxima[key] = max(maxima[key], abs(x - y))

    for key in ("arrivals", "dropped", "phase", "start_us"):
        assert cpu[key] == test[key], key
    for a, b in zip(cpu["emissions"], test["emissions"], strict=True):
        assert (a["cell"], a["emission_us"]) == (b["cell"], b["emission_us"])
        measure("crossing_us", [a["crossing_us"]], [b["crossing_us"]])
    for a, b in zip(cpu["frames"], test["frames"], strict=True):
        assert a["time_us"] == b["time_us"]
        measure("voltage_mV", a["voltage_mV"], b["voltage_mV"])
        measure("charge_fC", a["injected_fC"], b["injected_fC"])
    a, b = (r["checkpoint"]["body"] for r in (cpu, test))
    for key in a:
        if key in ("current_pA", "voltage_mV"):
            measure(key, a[key], b[key])
        else:
            assert a[key] == b[key], key
    assert all(maxima[k] <= BOUNDS[k] for k in BOUNDS), maxima
    return maxima


def identical(a, b):
    for key in ("frames", "arrivals", "emissions", "dropped", "checkpoint"):
        assert a[key] == b[key], key


def contention(doc):
    # 64 synchronous sources, four delay classes and alternating signs.
    out = deepcopy(doc)
    out["population"].update(
        count=65, threshold=[-64, "mV"], leak=[0, "nS"], refractory_us=50
    )
    out["until_us"] = out["clock"]["horizon_us"] = 1000
    out["observer"]["cells"] = [[7, 1, 0], [7, 1, 64]]
    out["pulses"] = [
        dict(
            doc["pulses"][0],
            id=i + 1,
            target=[7, 1, i],
            current=[16000, "pA"],
            end_us=1000,
        )
        for i in range(64)
    ]
    out["contacts"] = [
        dict(
            doc["contacts"][0],
            id=i + 1,
            **{"from": [7, 1, i]},
            to=[7, 1, 64],
            amplitude=[-1 if i % 2 else 1.125, "pA"],
            delay_us=(25, 50, 125, 250)[(i // 2) % 4],
        )
        for i in range(64)
    ]
    return out


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "relocated"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    library_hash = hashlib.sha256(
        (cli.parent / "point.metallib").read_bytes()
    ).hexdigest()
    fixture = prefix / "share/biosphere/examples/neuro-lif.json"
    doc = json.loads(fixture.read_bytes())
    cpu = run(doc, "cpu")
    single = run(doc, "single")
    shared = run(doc, "shared")
    private = run(doc, "private", chunk=127)
    identical(shared, private)
    assert shared["placement"]["ring_slots"] == 41
    assert shared["arrivals"] == [{"arrival_us": 28750, "contact": 10, "generation": 1}]
    report = {
        "bounds": BOUNDS,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "full": compare(cpu, shared),
        "single_vs_batch": compare(single, shared),
        "shared": shared["placement"],
        "private": private["placement"],
        "routes": {},
    }
    for src in ("cpu", "private"):
        saved = run(dict(doc, until_us=28000), src)
        (event,) = saved["checkpoint"]["body"]["pending"]
        assert event == shared["arrivals"][0]
        damaged = deepcopy(saved)
        damaged["checkpoint"]["body"]["pending"][0]["generation"] += 1
        run(doc, "shared", damaged, error="digest")
        invalid = dict(
            event, boundary_us=28000, generation=2, action="suppress_delivery"
        )
        run(dict(doc, branch=invalid), "private", saved, error="generation")
        ref = run(doc, "cpu", saved)
        for dst in ("cpu", "shared"):
            resumed = run(doc, dst, saved)
            if src == "private" and dst == "shared":
                assert resumed["checkpoint"] == shared["checkpoint"]
                assert saved["frames"] + resumed["frames"] == shared["frames"]
            route = f"{src}/{dst}"
            report["routes"][route] = compare(ref, resumed)
            for action in ("sham", "suppress_delivery"):
                branch = dict(doc, branch=dict(event, boundary_us=28000, action=action))
                output = run(branch, dst, saved)
                compare(run(branch, "cpu", saved), output)
                if action == "sham":
                    assert output["frames"] == resumed["frames"] and output[
                        "arrivals"
                    ] == [event]
                else:
                    assert not output["arrivals"] and output["dropped"] == [
                        dict(event, reason=action)
                    ]
                    assert all(
                        frame["voltage_mV"][1] == -65 for frame in output["frames"]
                    )
                    due = run(dict(branch, until_us=28750), dst, saved)
                    suffix = run(doc, dst, due)
                    assert suffix["checkpoint"] == output["checkpoint"]
                    assert suffix["dropped"] == output["dropped"]
    # A receptor must be able to cause a downstream spike, not just a trace change.
    cascade = deepcopy(doc)
    cascade["population"].update(threshold=[-64, "mV"], leak=[0, "nS"])
    cascade["pulses"][0].update(current=[16000, "pA"], end_us=25)
    edge = cascade["contacts"][0]
    edge.update(amplitude=[16000, "pA"], delay_us=25, tau_us=100)
    cascade["contacts"].append(
        dict(edge, id=20, **{"from": [7, 1, 256]}, to=[7, 1, 17])
    )
    cascade["until_us"] = 200
    cascade["observer"]["cells"].append([7, 1, 17])
    chain = run(cascade, "private", chunk=3)
    assert [(e["cell"], e["emission_us"]) for e in chain["emissions"]] == [
        (0, 25),
        (256, 75),
        (17, 125),
    ]
    report["cascade"] = compare(run(cascade, "cpu"), chain)
    stress = contention(doc)
    oracle = run(stress, "cpu")
    assert len(oracle["emissions"]) == 64 * 14
    dense = run(stress, "private", chunk=7)
    report["coincident"] = {
        "errors": compare(oracle, dense),
        "emissions": len(dense["emissions"]),
        "arrivals": len(dense["arrivals"]),
        "pending": len(dense["checkpoint"]["body"]["pending"]),
        "ring_slots": dense["placement"]["ring_slots"],
    }
    stress["contacts"].reverse()
    identical(dense, run(stress, "shared", chunk=1))
    # Resume with nonzero receptor traces, coincident due events and new emissions.
    for src in ("cpu", "private"):
        saved = run(dict(stress, until_us=250), src, chunk=3)
        for dst in ("cpu", "shared"):
            reference = run(stress, "cpu", saved)
            compare(reference, run(stress, dst, saved, chunk=5))
    for at in (25, 50, 75, 250, 275, 975):
        prefix_result = run(dict(stress, until_us=at), "private", chunk=4)
        suffix = run(stress, "shared", prefix_result, chunk=3)
        for key in ("frames", "arrivals", "emissions"):
            assert prefix_result[key] + suffix[key] == dense[key], (at, key)
        assert dense["checkpoint"] == suffix["checkpoint"]
    partial = deepcopy(doc)
    partial.update(contacts=[], until_us=100)
    partial["pulses"][0].update(start_us=12, end_us=83)
    compare(run(partial, "cpu"), run(partial, "private"))
    run(partial, "shared", chunk=0, error="integer")
    run(partial, "auto", error="shared or private")
    run(
        dict(partial, metal_batch={"ticks": 3, "storage": "shared"}),
        "cpu",
        error="explicit Metal",
    )
    oversized = deepcopy(doc)
    oversized["contacts"][0]["delay_us"] = 1_000_000_000
    run(oversized, "private", error="ring exceeds")
    overload = deepcopy(stress)
    overload["contacts"] = [dict(stress["contacts"][0], id=i + 1) for i in range(2400)]
    initial = run(dict(overload, until_us=75), "private")
    run(overload, "private", initial, error="device error 16")
    compare(
        run(dict(overload, until_us=100), "cpu", initial),
        run(dict(overload, until_us=100), "shared", initial),
    )
    if len(sys.argv) == 3:
        with Path(sys.argv[2]).open("x") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
