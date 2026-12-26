"""Installed Life attribution, independent fork agreement and fail-closed controls."""

import hashlib
import json
import subprocess
import sys
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run([cli, *args], text=True, capture_output=True, check=False, timeout=90)
    assert p.returncode == code, (args, p.stderr, p.stdout[:200])
    if code:
        return p.stderr
    if args[0] == "project":
        return json.loads(p.stdout)


def test(target, *opts, at=12, source=None, code=0):
    return call(
        "project", "attribute", source or trace, str(target), "--at", str(at), *opts, code=code
    )


def wall_frames(removed):
    # Independent set-based oracle for the fixed-zero starter glider.
    live = {(1, 0), (2, 1), (0, 2), (1, 2), (2, 2)} - {(j % 11, j // 11) for j in removed}
    points = list(product(range(11), range(9)))
    frames = []
    for _ in range(9):
        frames.append({y * 11 + x for x, y in live})
        neighbors = {
            p: sum(max(abs(p[0] - x), abs(p[1] - y)) == 1 for x, y in live) for p in points
        }
        live = {p for p, n in neighbors.items() if n == 3 or (n == 2 and p in live)}
    return frames


with TemporaryDirectory() as folder:
    root = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    cli = root / "bin/biosphere"
    examples = root / "share/biosphere/examples"
    trace = root / "life.json"
    call("run", examples / "life.yaml", root / "life")
    call("project", "trace", root / "life", "--run", "torus", "--export", trace)
    original = trace.read_bytes()
    events = json.loads(original)["events"]
    # Site 25 is dead with exactly one live neighbor (37). It needs two more
    # neighbors to be born, or one new neighbor and a live center to survive.
    target = 13 * 99 + 25
    preview = test(events[target]["id"], "--pairs", "--preview")
    plan = preview["plan"]
    assert plan["tests"] == 45 and plan["arms"] == 91 and "results" not in preview
    assert plan["eligible_sites"] == [13, 14, 15, 24, 25, 26, 35, 36, 37]
    out = root / "report.json"
    assert "plan digest mismatch" in test(
        target, "--expect-plan", preview["plan_sha256"], "--export", out, code=2
    )
    assert not out.exists()
    summary = test(target, "--pairs", "--expect-plan", preview["plan_sha256"], "--export", out)
    assert summary["counts"]["changed"] == 28
    report = json.loads(out.read_text())
    assert report["plan_sha256"] == preview["plan_sha256"] == summary["plan_sha256"]
    assert report["sha256"] == summary["sha256"]
    assert report["minimal_flips"] == [
        list(pair) for pair in combinations(plan["eligible_sites"][:-1], 2)
    ]
    assert all(r["delta"] == 0 for r in report["results"][:9])
    assert all(r["sham_matched"] for r in report["results"])
    assert sum(r["interaction"] for r in report["results"][9:]) == 28
    assert "already exists" in test(target, "--export", out, code=2)
    assert json.loads(out.read_text()) == report
    single = test(13 * 99 + 37)
    assert single["minimal_flips"] == [[j] for j in (25, 26, 27, 36, 38, 47, 48)]
    assert single["results"][4]["status"] == "recovered"
    assert single["results"][4]["different_ticks"] == [12]
    assert single["results"][-1]["status"] == "unchanged"
    assert test(target, "--live-only")["plan"]["tests"] == 1
    assert test(target, "--sites", "14", "13", "--pairs")["minimal_flips"] == [[13, 14]]
    assert "distinct producers" in test(target, "--sites", "0", code=2)
    assert "distinct producers" in test(target, "--sites", "13", "13", code=2)
    assert "after" in test(target, at=13, code=2)
    assert "limit" in test(48 * 99, "--pairs", code=2)
    assert "unknown event" in test("absent", code=2)

    # Compare every byte of the edited trajectory against an independent E05 fork.
    call("fork", root / "life", examples / "life-fork.json", root / "fork")
    summary = json.loads((root / "fork/reports/summary.json").read_text())
    result = test(48 * 99, "--sites", "37")
    for role in ("control", "intervention"):
        run = next(r for r in summary["runs"] if r["treatment"] == role)
        output = root / "fork" / run["source"] / "output"
        trajectory = b"".join((output / f"{tick}.life").read_bytes()[28:] for tick in range(12, 49))
        actual = (
            result["control_sha256"]
            if role == "control"
            else result["results"][0]["trajectory_sha256"]
        )
        assert actual == hashlib.sha256(trajectory).hexdigest()
    branch = root / "edit.json"
    call(
        "project",
        "trace",
        root / "fork",
        "--run",
        "intervention",
        "--parent",
        root / "life",
        "--export",
        branch,
    )
    assert "later journal" in test(13 * 99 + 38, source=branch, at=11, code=2)
    undo = test(13 * 99 + 38, "--sites", "37", source=branch)
    assert (
        undo["plan"]["candidates"][0]["event"]
        == json.loads(branch.read_text())["events"][13 * 99]["id"]
    )
    assert undo["results"][0]["value"] == events[13 * 99 + 37]["writes"][0]["value"]
    assert trace.read_bytes() == original

    wall = root / "wall.json"
    call("project", "trace", root / "life", "--run", "wall", "--export", wall)
    site = 47
    removals = test(8 * 99 + site, "--live-only", "--pairs", at=0, source=wall)
    baseline = wall_frames([])
    assert removals["plan"]["tests"] == 15
    assert removals["control_series"] == [int(site in cells) for cells in baseline]
    for row in removals["results"]:
        changed = wall_frames([e["site"] for e in row["edits"]])
        diffs = [a ^ b for a, b in zip(baseline, changed)]
        assert row["grid_hamming"] == list(map(len, diffs))
        assert row["different_ticks"] == [t for t, d in enumerate(diffs) if site in d]
        assert row["delta"] == int(site in changed[-1]) - int(site in baseline[-1])

    # Reject either a bad control or a bad sham before evaluating a treatment.
    sys.path.insert(0, str(root / "share/biosphere/project-runtime"))
    from runtime.attribution import experiment

    for arms, reason in (([b"bad"], "control"), ([bytes([0, 0]), b"bad"], "sham")):
        try:
            experiment(
                {"candidates": [{"site": 0}], "pairs": False},
                [[0], [0]],
                lambda _, queue=arms: queue.pop(0),
            )
        except ValueError as exc:
            assert reason in str(exc)
        else:
            raise AssertionError("invalid comparison accepted")
