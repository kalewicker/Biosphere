"""Independent delayed-cue scoring, inheritance isolation and censored adaptation costs."""

import json
import subprocess
import sys
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def invoke(*args, fail=False):
    p = subprocess.run(
        [cli, "project", "learning", *args], capture_output=True, timeout=45, check=False
    )
    if fail:
        assert p.returncode == 2 and not p.stdout
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def feature(case):
    # The accumulator starts at magnitude four. Only five unanimous opposing
    # distractors can reverse a bit for the delays in this design.
    word = case[0]
    if len(case) == 6:
        ones = zeros = 4095
        for x in case[1:]:
            ones &= x
            zeros &= ~x
        word = (word | ones) & ~zeros
    return word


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
    from engines.neural import evaluation as ev

    cli = tmp / "bin/biosphere"
    report = invoke()
    saved = tmp / "evaluation.json"
    saved.write_text(json.dumps(report, indent=2))
    assert invoke("--verify", saved) == {"verified": True}
    assert ev.retention(Q(4, 5), [Q(4, 5)], Q(3, 5)) == {"change": "-1/5", "forgetting": "1/5"}
    assert ev.retention(Q(4, 5), [Q(9, 10)], Q(3, 5))["forgetting"] == "3/10"
    curve = [(0, 0, Q(1, 2)), (16, 96, Q(3, 4)), (32, 192, Q(1, 2))]
    assert ev.mastery(curve, Q(3, 4)) == {
        "trials": 16,
        "work_to_mastery": 96,
        "censored": False,
        "observed_trials": 32,
        "observed_work": 192,
    }
    assert ev.mastery(curve, Q(4, 5)) == {
        "trials": None,
        "work_to_mastery": None,
        "censored": True,
        "observed_trials": 32,
        "observed_work": 192,
    }
    assert ev.mastery(curve, Q(1, 2))["trials"] == 0
    raw = set()
    readouts = set()
    decks = report["splits"]
    for k, cases in decks.items():
        test = k.startswith("test")
        n = 32 if test else 16
        assert Counter((len(c) - 1, c[0] & 1) for c in cases) == {
            (d, v): n for d in ((3, 5) if test else (1, 2)) for v in (0, 1)
        }
        for c in cases:
            assert c[0] not in raw and feature(c) not in readouts
            raw.add(c[0])
            readouts.add(feature(c))
            assert ev.recall(c) == feature(c)
            if test:
                assert c[1] == c[2]
    assert len(raw) == len(readouts) == 512
    rows = {(r["founder"], r["arm"]): r for r in report["rows"]}
    assert len(rows) == len(report["rows"]) == 56
    assert len(report["contrasts"]) == 16
    frozen = report["summary"]["frozen"]
    assert frozen["founders"] == frozen["censored"] == 8
    assert frozen["censored_trials"] == 512 and frozen["censored_work"] == 3072
    assert frozen["mean_transfer"] == frozen["mean_retention_change"] == "0"
    for p in report["parents"]:
        f = p["founder"]
        base = rows[f, "static"]["states"]["initial"]
        inherited = rows[f, "inherited"]["states"]["initial"]
        assert inherited == dict(base, units=[dict(u, usage=0) for u in p["units"]])
        assert inherited["episode"] == inherited["work"] == 0
        assert all(u["weight"] == base["initial"][u["id"]] for u in base["units"])
        start = rows[f, "growing"]["states"]["initial"]
        assert start == rows[f, "shuffled"]["states"]["initial"]
        assert rows[f, "frozen_start"]["states"]["initial"] == dict(start, arm="frozen6")
    for (_, arm), row in rows.items():
        states = row["states"]
        scores = row["scores"]
        metrics = row["metrics"]
        for stage, state in states.items():
            for task in ("A", "B"):
                cases = decks["test_" + task]
                actions = "".join(predict(state, feature(case)) for case in cases)
                assert actions == scores[stage][task]["actions"]
                hits = Counter()
                for action, case in zip(actions, cases, strict=True):
                    if (action == "+") == ((case[0] & 1) == int(task == "A")):
                        hits[str(len(case) - 1)] += 1
                assert hits == Counter(scores[stage][task]["by_delay"])
                assert sum(hits.values()) == scores[stage][task]["correct"]
        if "frozen" in arm:
            assert states["initial"]["units"] == states["B64"]["units"]
        assert states["repair_work"]["work"] == states["sham_work"]["work"]
        assert states["repair_exposure"]["episode"] == states["sham_exposure"]["episode"] == 160
        assert states["repair_exposure"]["work"] + 32 == states["sham_exposure"]["work"]
        assert len(states["lesion"]["units"]) + 1 == len(states["B64"]["units"])
        assert states["fresh_B"]["work"] == states["B64"]["work"] - states["A64"]["work"]
        assert Q(metrics["transfer"]) == Q(
            scores["B64"]["B"]["correct"] - scores["fresh_B"]["B"]["correct"], 128
        )
        assert Q(metrics["retention"]["change"]) == Q(
            scores["B64"]["A"]["correct"] - scores["A64"]["A"]["correct"], 128
        )
        crossings = [
            i * 16
            for i, k in enumerate(("A64", "B16", "B32", "B48", "B64"))
            if scores[k]["B"]["correct"] >= 96
        ]
        assert metrics["mastery"]["trials"] == min(crossings, default=None)
        assert metrics["mastery"]["censored"] == (not crossings)
    assert all(
        r["metrics"]["mastery"]["censored"] for (_, arm), r in rows.items() if arm == "frozen"
    )
    report["rows"][0]["metrics"]["transfer"] = "999"
    saved.write_text(json.dumps(report))
    invoke("--verify", saved, fail=True)
