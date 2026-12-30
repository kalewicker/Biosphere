"""Independent movement, replay, budget and reversible intervention checks."""

import json
import subprocess
import sys
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def invoke(*args, fail=False):
    p = subprocess.run(
        [cli, "project", "development", *args], capture_output=True, timeout=45, check=False
    )
    if fail:
        assert p.returncode == 2 and not p.stdout
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def predict(state, word):
    value = sum(
        u["weight"] * (1 if word & (1 << state["sensors"][u["id"]]) else -1) for u in state["units"]
    )
    return "+" if value >= 0 else "-"


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from engines.neural import development as dev
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    report = invoke()
    saved = tmp / "report.json"
    saved.write_text(json.dumps(report))
    assert invoke("--verify", saved) == {"verified": True}
    founders = list(range(901, 909))
    assert len(report["records"]) == 24
    arms = {
        a: {r["founder"]: r for r in report["records"] if r["arm"] == a}
        for a in ("interactive", "recorded", "isolated")
    }
    for group in arms.values():
        assert sorted(group) == founders
    frames = report["frames"]
    assert len(frames) == 128

    def label(cue, task):
        offset = 0 if task == "A" else 2
        return 1 if sum((cue >> i) & 1 for i in range(offset, offset + 3)) >= 2 else -1

    rows, _ = dev.curriculum()

    def settle(frame, actions):
        t = frame["tick"]
        positions = [(p + a) % 8 for p, a in zip(frame["locations"], actions, strict=True)]
        demand = Counter(positions)
        stocks = [
            min(5, max(0, s - demand[i]) + 2 * int((t + i) % 3 == 0))
            for i, s in enumerate(frame["opening"])
        ]
        return positions, stocks

    for t, f in enumerate(frames):
        assert f["tick"] == t
        p, s = settle(f, f["actions"])
        assert f["settlement"]["positions"] == p and f["settlement"]["stocks"] == s
        if t < 127:
            assert frames[t + 1]["locations"] == p and frames[t + 1]["opening"] == s
        for i, pos in enumerate(f["locations"]):
            stocks = f["opening"]
            assert f["labels"][i] == (1 if stocks[(pos + 1) % 8] >= stocks[pos - 1] else -1)
    interventions = report["interventions"]
    assert len(interventions) == 127 * 8
    for j, w in enumerate(interventions):
        t, i = divmod(j, 8)
        assert w["tick"] == t and w["founder"] == founders[i]
        actions = frames[t]["actions"].copy()
        actions[i] *= -1
        assert w["forced"] == actions[i]
        p, s = settle(frames[t], actions)
        alternative = [rows[t + 1][x][int(s[(x + 1) % 8] >= s[x - 1])] for x in p]
        original = frames[t + 1]["cues"]
        assert original[i] != alternative[i] == w["interactive_next"]
        assert w["peer_changes"] == [
            founders[k] for k in range(8) if k != i and alternative[k] != original[k]
        ]
        assert w["recorded_next"] == arms["recorded"][founders[i]]["cues"][t + 1]
    assert sum(bool(w["peer_changes"]) for w in interventions) == 176
    for i, f in enumerate(founders):
        live = arms["interactive"][f]
        recorded = arms["recorded"][f]
        assert live["cues"] == [frame["cues"][i] for frame in frames]
        assert live["actions"] == [frame["actions"][i] for frame in frames]
        assert recorded["source"] == founders[(i + 1) % 8]
        assert recorded["cues"] == arms["interactive"][recorded["source"]]["cues"]
        assert recorded["actions"] != arms["interactive"][recorded["source"]]["actions"]
        assert all(
            group[f]["initial_sha256"] == digest(report["initial"][i]) for group in arms.values()
        )
    battery = report["battery"]
    reserved = report["repair"] + battery["A"] + battery["B"]
    assert len(set(reserved)) == 544
    for r in report["records"]:
        assert r["budget"] == {
            "actions": 128,
            "sensor_bits": 1536,
            "feedback": 128,
            "unit_presentations": 768,
            "probe_work": 20480,
            "recovered_additional_work": 176,
            "recovered_additional_trials": 32,
            "sham_final_additional_work": 192,
            "sham_final_additional_trials": 32,
            "total_work": 21616,
        }
        assert len(set(r["cues"])) == 128 and not set(reserved).intersection(r["cues"])
        assert r["feedback"] == [label(c, "A" if t < 64 else "B") for t, c in enumerate(r["cues"])]
        stages = r["stages"]

        def units(stage, stages=stages):
            return {u["id"]: u for u in stages[stage]["state"]["units"]}

        start = units("trained")
        key = min(start, key=lambda k: (-abs(start[k]["weight"]), k))
        removed = start.pop(key)
        assert key == r["masked_id"] and start == units("masked")
        released = units("released")
        assert released.pop(key) == removed and released == units("adapted")
        for stage in stages.values():
            for task, cues in battery.items():
                assert stage["hits"][task] == sum(
                    predict(stage["state"], c) == ("+" if label(c, task) == 1 else "-")
                    for c in cues
                )
    for arm, group in arms.items():
        for stage, scores in report["accuracy"][arm].items():
            for task, score in scores.items():
                assert Q(score) == Q(
                    sum(r["stages"][stage]["hits"][task] for r in group.values()), 2048
                )
    report["records"][0]["stages"]["released"]["state"]["units"][0]["usage"] += 1
    saved.write_text(json.dumps(report))
    invoke("--verify", saved, fail=True)
