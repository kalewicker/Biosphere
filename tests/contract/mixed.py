"""Installed stochastic and numerical coupling, competition and exact continuation."""

import json
import math
import subprocess
import sys
from copy import deepcopy
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, timeout=45, check=False
    )
    assert p.returncode == 0, (args, p.stderr, p.stdout[-500:])
    return json.loads(p.stdout)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected rejection")


def row(event, key):
    return next(r for r in event["mixed"]["laws"] if r["law"] == key)


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime import environment, mixed

    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/sdk-templates/environment"
    project = base / "project.json"
    doc = json.loads(project.read_text())
    doc["tasks"][0]["recipe"] = "mixed.json"
    project.write_text(json.dumps(doc))
    plugin = call("plan", project)["tasks"][0]["plugin"]
    spec = plugin["mixed"]
    root = tmp / "run"
    call("submit", root, project)
    result = call("run", root)["tasks"]["water/loop"]

    def trace(key):
        return call("inspect", root, "water/" + key)["attempts"][0]["report"]["runs"][0][
            "exchanges"
        ]

    events = trace("loop")
    assert len(events) == 24 and trace("suffix") == events[5:]
    assert [e["signals"]["fast/enabled"] for e in events[:3]] == [False, False, True]
    assert events[0]["ports"]["fast/hungry"] is False
    assert [e["mixed"]["values"]["charge"] for e in events[:3]] == [0.5, 1, 0.25]
    reset = row(events[2], "reset")
    assert reset["sample"] == 0.5 and reset["probability"] == -math.expm1(-1.5)
    assert row(events[2], "integrate")["blockers"] == ["reset"]
    out = root / "attempts" / result["selected"] / "result"

    def body(t):
        return json.loads((out / f"{t}.json").read_bytes())["body"]

    previous = body(5)
    assert previous["state"]["mixed"]["sums"]["reset"] == 0.625
    reply = body(10)
    environment.verify_interval(plugin, reply, 5, 10, previous)
    for fault in ("draw", "values", "sums"):
        bad = deepcopy(reply)
        if fault == "draw":
            row(bad["exchanges"][0], "reset")["draw"] = 0.125
        else:
            bad["state"]["mixed"][fault]["reset" if fault == "sums" else "charge"] += 1
        rejects(environment.verify_interval, plugin, bad, 5, 10, previous)

    ports = {"source/enabled": True}
    signals = {"fast/enabled": True}

    def step(cfg):
        return mixed.advance(cfg, mixed.initial(cfg), ports, signals, 1)

    def valid(cfg):
        mixed.validate(cfg, plugin["ports"], 24)

    for key, value in (
        ("sampling", "current"),
        ("targets", ["drive", "drive"]),
        ("input", "unbound"),
        ("bias", True),
        ("period", 0),
    ):
        bad = deepcopy(spec)
        bad["laws"]["integrate"][key] = value
        rejects(valid, bad)
    rejects(valid, dict(spec, conflict="implicit"))
    rejects(valid, dict(spec, sensors={"power": "fast/cycles"}))
    for kind, bias in (("hazard", -1), ("probability", 1.1)):
        bad = deepcopy(spec)
        bad["laws"]["start"].update(kind=kind, gain=0, bias=bias)
        rejects(valid, bad)
    cfg = deepcopy(spec)
    cfg["initial"].update(b=0, c=0, d=0)
    jump = cfg["laws"].pop("start")
    cfg["laws"].pop("reset")
    for key, targets in zip("ABC", (["drive", "b"], ["b", "c"], ["c", "d"]), strict=True):
        cfg["laws"][key] = dict(jump, period=1, targets=targets, value=2, priority=3)
    valid(cfg)
    expected = step(cfg)
    assert expected[0]["values"] == {"charge": 0.5, "drive": 2, "b": 2, "c": 2, "d": 2}
    assert [r["status"] for r in expected[2]["laws"]] == [
        "accepted",
        "blocked",
        "accepted",
        "accepted",
    ]
    for order in permutations(cfg["laws"].items()):
        assert step(dict(cfg, laws=dict(order))) == expected
    before = mixed.initial(cfg)
    rejects(mixed.advance, dict(cfg, conflict="reject"), before, ports, signals, 1)
    assert before == mixed.initial(cfg)
    del cfg["laws"]["B"]
    assert step(cfg)[2]["laws"][1]["draw"] == expected[2]["laws"][2]["draw"]
    cfg["laws"]["A"].update(op="add", targets=["charge"])
    assert step(dict(cfg, conflict="reject"))[0]["values"]["charge"] == 2.5
    cfg["laws"]["A"].update(gain=2)
    rejects(step, cfg)
    cfg["laws"]["A"].update(gain=0)
    assert step(cfg)[2]["laws"][0]["status"] == "miss"
    cfg["initial"]["drive"] = 1e308
    cfg["laws"]["integrate"]["gain"] = 2
    rejects(step, cfg)
