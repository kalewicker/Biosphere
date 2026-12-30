"""Installed DIS06 controller. Authorization is separate from recorded evidence."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def command(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, check=False, timeout=60
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[-400:])
    return p.stderr if code else json.loads(p.stdout)


def control(*args, code=0):
    return command("controller", root, *args, code=code)


def start(mode, targets, limits=None, permitted=None, source=None):
    manifest = json.loads((examples / "controller-project.json").read_text())
    manifest["tasks"] = [
        {"id": key, "kind": "study", "recipe": source or "controller-life.yaml"} for key in targets
    ]
    manifest["limits"]["disk_mib"] = 512
    path = examples / "case.json"
    path.write_text(json.dumps(manifest))
    command("submit", root, path)
    policy = deepcopy(original)
    policy.update(mode=mode, targets={"trial/" + k: v for k, v in targets.items()})
    policy["budget"].update(limits or {})
    if permitted is not None:
        policy["permitted"] = permitted
    path.write_text(json.dumps(policy))
    preview = control("--policy", path)
    assert not preview["authorized"]
    assert "exact current grant" in control("--policy", path, "--authorize", "unreviewed", code=2)
    assert "controller" not in command("status", root)
    assert control("--policy", path, "--authorize", preview["grant"]["id"])["authorized"]
    assert "finish" in control("--decide", code=2)
    command("run", root)
    return control("--decide")


with TemporaryDirectory() as work:
    folder = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", folder],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = folder / "bin/biosphere"
    examples = folder / "share/biosphere/examples"
    original = json.loads((examples / "controller.json").read_text())
    rule = original["targets"]["trial/life"]
    pin = dict(rule, operation="checkpoint")
    root = folder / "observe"
    (decision,) = start("observe", {"life": rule})
    assert decision["status"] == "hypothetical" and not decision["reasons"]
    assert "pending" in control("--approve", decision["id"], code=2)
    status = command("status", root)
    assert len(status["tasks"]) == 1 and not any(status["controller"]["spent"].values())
    assert control("--decide") == [decision] and command("status", root)["head"] == status["head"]

    root = folder / "review"
    decisions = start("recommend", {"a": rule, "b": rule, "c": pin, "d": pin})
    assert all(d["status"] == "pending" for d in decisions)
    assert len(command("status", root)["tasks"]) == 4
    assert decisions[0]["cost"] == {"actions": 1, "trials": 2, "disk_mib": 16, "run_seconds": 240}
    assert control("--reject", decisions[2]["id"])["status"] == "rejected"
    assert control("--approve", decisions[0]["id"])["status"] == "issued"
    assert "pending" in control("--approve", decisions[0]["id"], code=2)
    assert "budget_exhausted" in control("--approve", decisions[1]["id"])["reasons"]
    result = command("run", root)
    assert control("--revoke")["revoked"]
    assert "paused_or_revoked" in control("--approve", decisions[3]["id"])["reasons"]
    assert len(result["tasks"]) == 5 and all(
        t["state"] == "completed" for t in result["tasks"].values()
    )
    assert result["controller"]["spent"] == decisions[0]["cost"]
    assert len(control("--decide")) == 4

    root = folder / "act"
    actions = start(
        "act",
        {
            "a": pin,
            "b": pin,
            "c": dict(pin, locked=True),
            "d": dict(pin, calibrated=False),
            "e": rule,
            **{
                role: dict(pin, roles={"wall": role, "torus": "discovery"})
                for role in ("sham", "validation", "control", "random_reserve")
            },
        },
        permitted=["checkpoint"],
    )
    by_key = {d["key"]: d for d in actions}
    assert actions[0]["status"] == "issued" and all(d["status"] == "refused" for d in actions[1:])
    assert "budget_exhausted" in by_key["trial/b"]["reasons"]
    assert "locked_or_unspecified" in by_key["trial/c"]["reasons"]
    assert "uncalibrated" in by_key["trial/d"]["reasons"]
    assert "operation_not_permitted" in by_key["trial/e"]["reasons"]
    for role in ("sham", "validation", "control", "random_reserve"):
        assert "protected_or_unknown_cohort" in by_key["trial/" + role]["reasons"]
    snapshots = control("--snapshot", actions[0]["id"])
    assert len(snapshots) == 2
    for run, snapshot in snapshots.items():
        c = snapshot["checkpoint"]
        assert c["run_id"] == run and c["step"] == 19
        assert hashlib.sha256(bytes.fromhex(snapshot["hex"])).hexdigest() == c["sha256"]
        assert hashlib.sha256(snapshot["manifest"].encode()).hexdigest() == c["manifest_sha256"]
    assert control("--decide") == actions
    assert command("status", root)["controller"]["spent"] == actions[0]["cost"]

    root = folder / "tamper"
    (pending,) = start("recommend", {"life": pin})
    report = next(root.glob("attempts/*/result/reports/summary.json"))
    with report.open("a") as stream:
        stream.write(" ")
    denied = control("--approve", pending["id"])
    assert denied["status"] == "refused" and "changed report" in denied["diagnostic"]
    assert not any(command("status", root)["controller"]["spent"].values())

    root = folder / "budget"
    (denied,) = start("act", {"life": rule}, {"run_seconds": 239})
    assert denied["reasons"] == ["budget_exhausted"]
    root = folder / "sparse"
    (refused,) = start("act", {"life": pin}, source="life.yaml")
    assert refused["status"] == "refused" and "unit-stride" in refused["diagnostic"]
    root = folder / "locked"
    (examples / "locked.yaml").write_text(
        (examples / "controller-life.yaml").read_text().replace("diagnostic", "confirmatory")
    )
    (locked,) = start("act", {"life": pin}, source="locked.yaml")
    assert locked["reasons"] == ["locked_or_unspecified"]

    root = folder / "revoked"
    (issued,) = start("act", {"life": rule})
    assert issued["status"] == "issued"
    assert control("--revoke")["revoked"]
    assert [
        t["state"] for t in command("status", root)["tasks"].values() if t["kind"] == "restore"
    ] == ["cancelled"]

    root = folder / "periodic"
    (examples / "oscillator.yaml").write_text(
        (examples / "controller-life.yaml")
        .read_text()
        .replace("[[1, 1], [1, 2], [2, 1], [2, 2]]", "[[3, 3], [4, 3], [5, 3]]")
    )
    (periodic,) = start(
        "act", {"life": dict(pin, width=6, step=29, target="periodic")}, source="oscillator.yaml"
    )
    assert periodic["status"] == "issued"

    # Deterministic boundary without sleeping or changing the machine clock.
    sys.path.insert(0, str(folder / "share/biosphere/project-runtime"))
    from runtime.project import Project

    root = folder / "expiry"
    (issued,) = start("act", {"life": rule})
    assert issued["status"] == "issued"
    project = Project(root, cli.parent)
    with project.transaction() as state:
        deadline = state.granted_ns + original["budget"]["elapsed_seconds"] * 10**9
        with patch("runtime.project.time.time_ns", return_value=deadline - 1):
            assert not state.controller_expired()
        with patch("runtime.project.time.time_ns", return_value=deadline):
            assert state.select(root) is None
    assert [
        t["state"] for t in command("status", root)["tasks"].values() if t["kind"] == "restore"
    ] == ["cancelled"]
