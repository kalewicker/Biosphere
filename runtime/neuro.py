"""Bounded Studio current-step experiment using native point checkpoints."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

FIXTURE = Path(__file__).resolve().parents[1] / "examples/neuro-clamp.json"
STEP = 25
END = 24000
STREAMS = ("frames", "emissions", "arrivals", "dropped")


def execute(binary, request, prior=None):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "step.json"
        path.write_text(json.dumps(request))
        args = [binary / "biosphere", "substrate", path]
        if prior is not None:
            saved = path.with_name("prior.json")
            saved.write_text(json.dumps(prior))
            args.append(saved)
        metal = request["precision"] == "fp32"
        if metal:
            args.extend(["--backend", "metal"])
        result = subprocess.run(
            args, check=False, text=True, capture_output=True, timeout=30
        )
        if result.returncode:
            raise ValueError(result.stderr.strip() or "Point worker failed")
        data = json.loads(result.stdout)
        place = data["placement"]
        if place["backend"] != ("metal" if metal else "cpu") or place.get("fallback"):
            raise ValueError("Unexpected point placement")
        return data


def sweep(binary, current, start, duration, site, metal):
    if (
        start % STEP
        or duration % STEP
        or start < 0
        or duration <= 0
        or start + duration > END
    ):
        raise ValueError("Use 25 µs steps within the 24,000 µs recording.")
    config = json.loads(FIXTURE.read_text())
    pulse = config["pulses"][0]
    pulse.update(current=[current, "pA"], start_us=start, end_us=start + duration)
    pulse["target"][-1] = site
    if metal:
        config.update(precision="fp32", metal_batch={"ticks": 64, "storage": "private"})
    original = execute(binary, config)
    return {"kind": "neuro.clamp.study.v1", "request": config, "original": original}


def fork(binary, study, event):
    original = study["original"]
    if event not in original["arrivals"]:
        raise ValueError("Select a recorded delivery.")
    config = study["request"]
    at = event["arrival_us"]
    prior = execute(binary, dict(config, until_us=at))
    if event not in prior["checkpoint"]["body"]["pending"]:
        raise ValueError("Delivery missing at fork boundary")
    arms = {}
    for action in ("sham", "suppress_delivery"):
        command = dict(event, boundary_us=at, action=action)
        result = execute(binary, dict(config, branch=command), prior)
        if result["checkpoint"]["body"]["journal"] != [command]:
            raise ValueError("Unexpected intervention journal")
        arms[action] = result
    sham = arms["sham"]
    if any(prior[k] + sham[k] != original[k] for k in STREAMS):
        raise ValueError("Sham diverged from the original recording")
    edited = arms["suppress_delivery"]
    if edited["dropped"] != [dict(event, reason="suppress_delivery")] or edited[
        "arrivals"
    ] != [e for e in sham["arrivals"] if e != event]:
        raise ValueError("Unexpected delivery change in feed-forward circuit")
    return dict(study, fork={"event": event, "prefix": prior, **arms})


def trace(study, stream):
    branch = study["fork"]
    return branch["prefix"][stream] + branch["suppress_delivery"][stream]


def spikes(events, cell):
    return [e["emission_us"] for e in events if e["cell"] == cell]
