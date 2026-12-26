"""Matched stability, recovery and external dependence on small independent Life fixtures."""

import hashlib
import json
import subprocess
import sys
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run([cli, *args], capture_output=True, text=True, check=False, timeout=60)
    assert p.returncode == code, (args, p.stderr, p.stdout[:200])
    if code:
        return p.stderr
    if args[0] == "project":
        return json.loads(p.stdout)


def fixture(name, extra, base=None):
    recipe = examples / "organization.yaml"
    if extra != [2, 3]:
        text = recipe.read_text().replace(
            "[[2, 2], [3, 2], [2, 3], [3, 3], [2, 0], [3, 0]]",
            json.dumps([[i % 11, i // 11] for i in (base or block) + extra]),
        )
        recipe = root / (name + ".yaml")
        recipe.write_text(text)
    call("run", recipe, root / name)
    path = root / (name + ".json")
    call("project", "trace", root / name, "--run", "torus", "--export", path)
    return path


def assay(path, *args, code=0):
    return call("project", "organization", path, "420", "--at", "0", *args, code=code)


def oracle(initial):
    # Independent toroidal stencil and dense trajectory digest.
    live = set(initial)
    frames = []
    for _ in range(5):
        frames.append(bytes(i in live for i in range(99)))
        counts = [0] * 99
        for i in live:
            for x, y in product((-1, 0, 1), repeat=2):
                if x or y:
                    counts[((i // 11 + y) % 9) * 11 + (i % 11 + x) % 11] += 1
        live = {i for i, n in enumerate(counts) if n == 3 or (i in live and n == 2)}
    return hashlib.sha256(b"".join(frames)).hexdigest()


with TemporaryDirectory() as temp:
    root = Path(temp)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = root / "bin/biosphere"
    examples = root / "share/biosphere/examples"
    block = [24, 25, 35, 36]
    alone = fixture("block", [])
    d = assay(alone, "--pairs")
    s = d["summary"]
    assert d["isolated"] is None and s["isolation"]["status"] == "no_exterior_live_cells"
    assert d["plan"]["arms"] == 21
    assert s["recovered_singles"] == s["restored_single_sites"] == block
    assert s["joint_failures"] == list(map(list, combinations(block, 2)))
    assert len(s["conditional_losses"]) == 12
    assert all(r["sustained_from"] == 1 for r in d["native"]["damage"][:4])
    assert all(r["first_break"] == {"tick": 1, "reason": "gap"} for r in d["native"]["damage"][4:])
    assert all(not e["affected"] for e in s["member_influence"])
    assert s["path_sensitive_additions"] is None
    empty = assay(alone, "--probe-empty")
    assert 13 in empty["summary"]["path_sensitive_additions"]
    assert empty["summary"]["joint_failures"] is None
    assert "hold" in assay(alone, "--hold", "5", code=2)

    # The control drops site 13 on its own. Shape convergence is not replacement.
    transient = fixture("transient", [], [0, 1, 11, 13])
    converged = call("project", "organization", transient, "396", "--at", "0")
    last = converged["native"]["damage"][-1]
    assert last["sites"] == [13] and last["sustained_from"] == 2
    assert last["recovered"] and not last["restored_sites"]
    strict = call("project", "organization", transient, "396", "--at", "0", "--hold", "4")
    assert strict["native"]["damage"][-1]["recovered"] is False

    near = fixture("near", [2, 3])
    before = near.read_bytes()
    plan = assay(near, "--pairs", "--preview")
    assert "summary" not in plan and plan["plan"]["arms"] == 46
    output = root / "effects.json"
    assert "digest mismatch" in assay(
        near,
        "--pairs",
        "--hold",
        "3",
        "--expect-plan",
        plan["plan_sha256"],
        "--export",
        output,
        code=2,
    )
    assert not output.exists()
    summary = assay(near, "--pairs", "--expect-plan", plan["plan_sha256"], "--export", output)
    full = json.loads(output.read_text())
    assert summary["sha256"] == full["sha256"] and near.read_bytes() == before
    counts = full["summary"]["recovery_counts"]
    assert counts["native"]["single"] == {"tested": 4, "assessable": 4, "recovered": 2}
    assert counts["isolated"]["pair"] == {"tested": 6, "assessable": 6, "recovered": 0}
    assert full["summary"]["recovered_singles"] == [35, 36]
    assert full["summary"]["isolation"] == {
        "status": "intact_path_preserved",
        "recovery_changes": [{"sites": [j], "native": False, "isolated": True} for j in (24, 25)],
    }
    assert full["summary"]["path_sensitive_removals"] == [2, 3]
    assert full["native"]["exterior"][0]["member_effects"][0] == {
        "tick": 2,
        "missing": [24, 25],
        "gained": [],
    }
    assert full["isolated"]["damage"] == d["native"]["damage"]
    for context, seed in (("native", block + [2, 3]), ("isolated", block)):
        arm = full[context]
        assert arm["intact"]["trajectory_sha256"] == oracle(seed)
        for row in arm["damage"] + arm["exterior"]:
            assert row["sham_matched"] and row["trajectory_sha256"] == oracle(
                set(seed) - set(row["sites"])
            )
    assert "already exists" in assay(near, "--export", output, code=2)
    dependent = assay(fixture("dependent", [1]))
    assert dependent["summary"]["isolation"] == {
        "status": "intact_path_disrupted",
        "recovery_changes": None,
    }
    assert all(r["recovered"] is None for r in dependent["isolated"]["damage"])
    assert dependent["summary"]["recovery_counts"]["isolated"]["single"] == {
        "tested": 4,
        "assessable": 0,
        "recovered": None,
    }
    distant = assay(fixture("distant", [9]))
    assert distant["summary"]["isolation"]["recovery_changes"] == []
    assert distant["summary"]["path_sensitive_removals"] == []

    # The full population is fixed before replay, including empty probes.
    large = (
        (examples / "organization.yaml")
        .read_text()
        .replace("width: 11", "width: 13")
        .replace("height: 9", "height: 13")
    )
    (root / "large.yaml").write_text(large)
    call("run", root / "large.yaml", root / "large")
    call("project", "trace", root / "large", "--run", "torus", "--export", root / "large.json")
    assert "test limit" in call(
        "project",
        "organization",
        root / "large.json",
        "704",
        "--at",
        "0",
        "--probe-empty",
        "--preview",
        "--export",
        root / "refused.json",
        code=2,
    )
    assert not (root / "refused.json").exists()

    call("run", examples / "life.yaml", root / "glider")
    call("project", "trace", root / "glider", "--run", "torus", "--export", root / "glider.json")
    glider = call(
        "project", "organization", root / "glider.json", "2449", "--at", "12", "--object", "glider"
    )
    assert glider["summary"]["recovered_singles"] == []
    assert all(
        r["first_break"] == {"tick": 12, "reason": "gap"} for r in glider["native"]["damage"]
    )

    sys.path.insert(0, str(root / "share/biosphere/project-runtime"))
    from runtime.organization import context

    frames = [bytes(i in block for i in range(99))] * 5
    for arms, reason in (([b"bad"], "control"), ([b"".join(frames), b"bad"], "sham")):
        try:
            context(d["plan"], frames[0], lambda *_, queue=arms: queue.pop(0), b"".join(frames))
        except ValueError as exc:
            assert reason in str(exc)
        else:
            raise AssertionError("invalid baseline accepted")
