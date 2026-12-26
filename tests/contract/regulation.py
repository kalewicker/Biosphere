"""Installed E08 controller ablation, exposure transfer and exact balance checks."""

import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from fractions import Fraction as Q
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", "regulation", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert p.returncode == code, (p.stderr, p.stdout[:200])
    return p.stderr if code else json.loads(p.stdout)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = root / "bin/biosphere"
    config = root / "share/biosphere/examples/regulation.json"
    sys.path.insert(0, str(root / "share/biosphere/project-runtime"))
    from engines.coupled import world
    from runtime import regulation as reg

    cfg = json.loads(config.read_text())
    preview = call(config, "--preview")
    assert preview["plan"]["runs"] == 42 and "runs" not in preview
    export = root / "report.json"
    assert "digest mismatch" in call(config, "--expect-plan", "bad", "--export", export, code=2)
    assert not export.exists()
    view = root / "comparison.html"
    summary = call(
        config, "--expect-plan", preview["plan_sha256"], "--export", export, "--html", view
    )
    html = view.read_text()
    assert html.count("<svg ") == 5 and html.count("<polyline ") == 15
    assert summary["sha256"] in html and "Clipped dose" in html
    assert "completed run" in call(config, "--preview", "--html", view, code=2)
    data = json.loads(export.read_text())
    assert data.pop("sha256") == summary["sha256"] == digest(data)
    assert digest(data["plan"]) == preview["plan_sha256"]
    assert "already exists" in call(config, "--export", export, code=2)
    assert summary["outcomes"]["depletion"]["exposed"]["episodes"] == ["unresolved"]
    assert data["memory"] == {"exposed": [1, 1], "unexposed": [0, 0]}
    assert data["history"]["exposed"]["rows"][1]["agents"][0]["memory"] == 0
    assert data["history"]["exposed"]["rows"][2]["agents"][0]["memory"] == 1
    runs = data["runs"]
    sham = runs["sham"]
    for group in runs.values():
        assert group["reset"] == group["unexposed"]
        for key in reg.REPLAY:
            assert [r["agents"][0]["next"] for r in group[key + "_open"]["rows"]] == [
                r["agents"][0]["next"] for r in sham[key]["rows"]
            ]
            assert sham[key] == sham[key + "_open"]

    # Independently reconstruct agent and global balances, error and actuation delay.
    for trial in [
        *data["history"].values(),
        *(t for group in runs.values() for t in group.values()),
    ]:
        assert trial["initial"] == sham["native"]["initial"]
        stores = [Q(5)] * 2
        commands = [Q(1, 8)] * 2
        total_error = Q()
        previous = None
        for row in trial["rows"]:
            t = row["tick"]
            b = {k: Q(v) for k, v in row["ledger"].items()}
            assert previous is None or previous == b["before"]
            assert (
                b["residual"] == 0
                and b["before"] + Q(81, 16) + b["disturbance"]
                == b["processed"] + b["shock"] + b["after"]
            )
            assert (b["shock"] > 0) == (t == 12)
            previous = b["after"]
            assert sum(Q(a["intake"]) for a in row["agents"]) == b["transferred"]
            assert sum(Q(a["delivered"]) for a in row["agents"]) == b["disturbance"]
            for i, a in enumerate(row["agents"]):
                assert Q(a["applied"]) == commands[i]
                if t % 3:
                    assert Q(a["next"]) == commands[i]
                commands[i] = Q(a["next"])
                assert Q(a["sensed"]) == 5 + (t - 1) % 2 - stores[i]
                stores[i] += Q(a["intake"]) - a["processed"] + Q(a["delivered"])
                assert Q(a["store"]) == stores[i] and 0 <= stores[i] <= 12
                total_error += abs(5 + t % 2 - stores[i])
        assert total_error == Q(trial["metrics"]["absolute_error"])

    # Reversing settlement order and removing the assay wrapper preserves native dynamics.
    state = reg.start(cfg)
    for row in sham["native"]["rows"]:
        state, _ = world.step(state, reverse=True)
        assert row["state_sha256"] == digest(asdict(state))
    x = runs["depletion"]
    assert x["exposed"]["rows"][2]["agents"][0]["next"] == "3/16"
    assert x["reset"]["rows"][2]["agents"][0]["next"] == "5/32"
    assert runs["surplus"]["exposed"]["rows"][2]["agents"][0]["next"] == "1/16"
    assert x["exposed"]["metrics"]["episodes"][0]["status"] == "unresolved"
    assert x["reset"]["metrics"]["episodes"][0]["settled_from"] == 13
    raw_difference = Q(x["reset"]["metrics"]["absolute_error"]) - Q(
        x["exposed"]["metrics"]["absolute_error"]
    )
    assert (
        Q(data["comparisons"]["depletion"]["memory"]["raw_error_reduction"]) == raw_difference > 0
    )
    assert data["comparisons"]["repeated"]["native_feedback"]["status"] == "clipped_dose"
    assert data["comparisons"]["surplus"]["native_feedback"]["status"] == "higher_error"
    for label, comparisons in data["comparisons"].items():
        fb = comparisons["exposed_feedback"]
        assert (
            fb["response"]["first_changed_command_applied"] == 4 and fb["status"] == "lower_error"
        )
        assert fb["response"]["toward"] > 0
        for comparison in comparisons.values():
            if "error_reduction" in comparison:
                a, b = comparison["left"], comparison["right"]

                def error(arm, group=runs[label]):
                    return Q(group[arm]["metrics"]["absolute_error"]) - Q(
                        sham[arm]["metrics"]["absolute_error"]
                    )

                assert Q(comparison["error_reduction"]) == error(b) - error(a)
    episodes = runs["repeated"]["exposed"]["metrics"]["episodes"]
    assert [(e["through"], e["status"]) for e in episodes] == [
        (13, "unresolved"),
        (24, "recovered"),
    ]
    assert runs["sustained"]["exposed"]["metrics"]["episodes"][0]["last"] == 7
    variant = root / "variant.json"
    variant.write_text(json.dumps(dict(cfg, prime=[[2, -1]], challenges={"late": [[24, 1]]})))
    late = call(variant)
    assert late["comparisons"]["late"]["prior_exposure"]["status"] == "same_memory"
    assert (
        late["runs"]["late"]["exposed"]["metrics"]["episodes"][0]["status"]
        == "insufficient_followup"
    )
    variant.write_text(
        json.dumps(dict(cfg, prime=[[1, -12], [2, -12]], challenges={"loss": [[1, -12], [2, -12]]}))
    )
    clipped = call(variant)
    assert clipped["comparisons"]["loss"]["prior_exposure"] == {"status": "clipped_prime"}
    assert clipped["comparisons"]["loss"]["exposed_feedback"] == {
        "left": "exposed",
        "right": "exposed_open",
        "status": "clipped_dose",
    }
    for invalid in (
        {"prime": [[9, 1]]},
        {"reserve": True},
        {"hold": 0},
        {"challenges": {"sham": [[1, 1]]}},
        {"challenges": {"x": [[2, 1], [2, -1]]}},
        {"prime": [[1, 0]]},
        {"extra": 1},
    ):
        variant.write_text(json.dumps({**cfg, **invalid}))
        call(variant, "--preview", code=2)
