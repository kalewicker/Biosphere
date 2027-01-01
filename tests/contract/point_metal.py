"""Installed NM01 single-step reference. Bounds apply to these guarded inputs only."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

MV = 0.005
US = 5.0


def run(request, backend, previous=None, reject=False):
    src = root / "request.json"
    src.write_text(
        json.dumps({**request, "precision": "fp32" if backend == "metal" else "fp64"})
    )
    args = [cli, "substrate", src]
    if previous is not None:
        state = root / "previous.json"
        state.write_text(json.dumps(previous))
        args.append(state)
    if backend == "metal":
        args.extend(["--backend", "metal"])
    proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=45)
    if reject:
        assert proc.returncode == 2 and not proc.stdout, proc.stderr
        return proc.stderr
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    place = result["placement"]
    assert place["backend"] == backend
    if backend == "metal":
        steps = (request["until_us"] - result["start_us"]) // request["clock"][
            "interval_us"
        ]
        assert place["dispatches"] == steps > 0
        assert place["layout_dispatches"] == 1 and place["command_buffers"] == steps + 1
        assert (
            place["kernel"] == "point_v1" and place["device"] and not place["fallback"]
        )
        assert place["library_sha256"] == library_hash
        count = request["population"]["count"]
        assert place["host_read_bytes"] == count * 8 * steps
        assert (
            place["groups_per_dispatch"]
            == (count + place["width"] - 1) // place["width"]
        )
    return result


def compare(reference, observed):
    assert reference["arrivals"] == observed["arrivals"]
    assert reference["dropped"] == observed["dropped"]
    crossing = 0
    for a, b in zip(reference["emissions"], observed["emissions"], strict=True):
        assert a["cell"] == b["cell"] and a["emission_us"] == b["emission_us"], (a, b)
        crossing = max(crossing, abs(a["crossing_us"] - b["crossing_us"]))
    voltage = []
    for a, b in zip(reference["frames"], observed["frames"], strict=True):
        assert a["time_us"] == b["time_us"] and a["injected_fC"] == b["injected_fC"]
        voltage.extend(zip(a["voltage_mV"], b["voltage_mV"], strict=True))
    a, b = (r["checkpoint"]["body"] for r in (reference, observed))
    for key in a.keys() - {"voltage_mV"}:
        assert a[key] == b[key], key
    voltage.extend(zip(a["voltage_mV"], b["voltage_mV"], strict=True))
    error = max(abs(x - y) for x, y in voltage)
    assert error <= MV and crossing <= US, (error, crossing)
    return {
        "max_absolute_mV": error,
        "max_relative_floor_1mV": max(abs(x - y) / max(1, abs(x)) for x, y in voltage),
        "max_crossing_us": crossing,
        "observed_bins": [s["emission_us"] for s in observed["emissions"]],
    }


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    prefix = root / "relocated package"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    library = cli.parent / "point.metallib"
    library_hash = hashlib.sha256(library.read_bytes()).hexdigest()
    probe = json.loads(
        subprocess.check_output(
            [cli.parent / "biosphere-point-metal", "--probe"], timeout=30
        )
    )
    assert probe["library_sha256"] == library_hash and not probe["fallback"]
    assert probe["lengths"] == [0, 1, 31, 32, 33, 127, 257, 4099]
    assert probe["dispatches"] == 7 and probe["rejected_length"] == 4100
    assert probe["offset_bytes"] > 0 and probe["memory"] > 0
    for op in ("point_v1", "point_echo_v1"):
        assert 0 < probe[op]["width"] <= probe[op]["max_threads"]
    assert str(root) not in json.dumps(probe)
    fixture = prefix / "share/biosphere/examples/neuro-lif.json"
    doc = json.loads(fixture.read_bytes())
    cpu = run(doc, "cpu")
    gpu = run(doc, "metal")
    assert len(cpu["emissions"]) == len(cpu["arrivals"]) == 1
    evidence = {
        "probe": probe,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "placement": gpu["placement"],
        "bounds": {"voltage_mV": MV, "crossing_us": US},
        "full": compare(cpu, gpu),
        "restores": {},
        "tails": {},
    }
    partial = dict(doc, until_us=28000)
    for src in ("cpu", "metal"):
        saved = run(partial, src)
        (event,) = saved["checkpoint"]["body"]["pending"]
        assert event["arrival_us"] == 28750
        for dst in ("cpu", "metal"):
            result = run(doc, dst, saved)
            route = src + "/" + dst
            evidence["restores"][route] = compare(
                cpu | {"frames": cpu["frames"][1120:], "emissions": []}, result
            )
            if src == dst:
                full = cpu if src == "cpu" else gpu
                assert full["checkpoint"] == result["checkpoint"]
                assert saved["frames"] + result["frames"] == full["frames"]
            command = dict(event, boundary_us=28000, action="suppress_delivery")
            masked = run(dict(doc, branch=command), dst, saved)
            assert not masked["arrivals"] and masked["dropped"] == [
                dict(event, reason="suppress_delivery")
            ]
            assert all(f["voltage_mV"][1] == -65 for f in masked["frames"])
            sham = run(dict(doc, branch=dict(command, action="sham")), dst, saved)
            assert (
                sham["frames"] == result["frames"]
                and sham["arrivals"] == result["arrivals"]
            )
    for n in (1, 31, 32, 33, 127, 257, 4099):
        short = deepcopy(doc)
        short.update(until_us=100, contacts=[])
        short["clock"]["horizon_us"] = 100
        short["population"]["count"] = n
        short["observer"]["cells"] = [[7, 1, n - 1]]
        short["pulses"][0].update(target=[7, 1, n - 1], start_us=12, end_us=82)
        a, b = run(short, "cpu"), run(short, "metal")
        assert b["frames"][-1]["voltage_mV"][0] > -65
        evidence["tails"][str(n)] = compare(a, b)
    silent = deepcopy(doc)
    silent["pulses"][0]["current"] = [150, "pA"]
    evidence["asymptote"] = compare(run(silent, "cpu"), run(silent, "metal"))
    assert not evidence["asymptote"]["observed_bins"]
    passive = deepcopy(short)
    passive["population"].update(model="passive.rc.v1", leak=[0, "nS"])
    for field in ("refractory_us", "reset", "threshold", "spike_bin"):
        del passive["population"][field]
    evidence["ramp"] = compare(run(passive, "cpu"), run(passive, "metal"))
    assert "nonempty" in run(dict(doc, until_us=0), "metal", reject=True)
    library.rename(root / "hidden.metallib")
    run(doc, "metal", reject=True)
    if len(sys.argv) == 3:
        with Path(sys.argv[2]).open("x") as out:
            json.dump(evidence, out, indent=2)
            out.write("\n")
