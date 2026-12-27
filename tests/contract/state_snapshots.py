"""SYS09. Installed fresh-process restoration against a single uninterrupted interval."""

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def project(*args, fail=False):
    proc = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, check=False, timeout=60
    )
    assert proc.returncode == (2 if fail else 0), (args, proc.stderr[-800:], proc.stdout[-500:])
    return proc.stderr if fail else json.loads(proc.stdout)


def read(path):
    return json.loads(path.read_bytes())


def checkpoint(folder, tick):
    return read(folder / f"{tick}.json")["body"]


def run(root):
    project("submit", root, manifest)
    tasks = project("run", root)["tasks"]
    return {
        key.split("/")[1]: root / "attempts" / task["selected"] / "result"
        for key, task in tasks.items()
    }


def command(tick, *choices):
    return {"node": "fast", "parameter": "rate", "tick": tick, "choices": list(choices)}


if not __debug__:
    raise RuntimeError("run with assertions enabled")

with TemporaryDirectory() as directory:
    tmp = Path(directory)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from runtime.composition import call
    from runtime.environment import verify_interval
    from runtime.plan import compile_plan, digest
    from runtime.plugin import execute_one

    base = tmp / "share/biosphere/sdk-templates/open-water"
    manifest = base / "project.json"
    recipe = base / "recipe.json"
    doc = read(manifest)
    config = read(recipe)
    settings = config["parameter_edits"] = {
        "seed": 17,
        "commands": [command(3, 1, 2, 3), command(6, 1, 2, 3), command(9, 4), command(12, 1, 2, 3)],
    }
    doc["tasks"] = doc["tasks"][:1]
    manifest.write_text(json.dumps(doc))
    config["checkpoint_every"] = 16
    recipe.write_text(json.dumps(config))
    reference = run(tmp / "single")["loop"]
    expected = checkpoint(reference, 16)
    assert expected["first"] == 0 and len(expected["exchanges"]) == 16
    assert digest(expected["state"]) == (
        "f8eacf029b782889ec7504024763943cb4758f45e57ecc7f822294a37f177b1f"
    )

    doc["tasks"].extend(
        [
            {"id": "resume", "kind": "restore", "source": "loop", "step": 5},
            {"id": "again", "kind": "restore", "source": "resume", "step": 10},
        ]
    )
    manifest.write_text(json.dumps(doc))
    config["checkpoint_every"] = 5
    recipe.write_text(json.dumps(config))
    task = compile_plan(manifest, cli.parent)["tasks"][0]
    root = tmp / "segmented"
    paths = run(root)
    saved = checkpoint(paths["loop"], 5)
    state = saved["state"]
    assert state["parameters"] == {
        "version": 1,
        "cursor": 1,
        "schedule_sha256": digest(settings),
        "values": {"fast/rate": 1},
        "counters": {"fast/rate": 1},
    }
    assert state["queue"]["pending"] == expected["exchanges"][5]["events"]
    assert state["assemblies"]["source"]["memory"] == 2
    assert state["spent"]["rain"] == "4" and state["worlds"]["fast"]["cycles"] > 0
    assert state["ports"]["fast/inlet"]["request"] == "1"
    edits = [e["parameter_edit"] for e in expected["exchanges"] if "parameter_edit" in e]
    assert [e["draw_index"] for e in edits] == [0, 1, None, 2]
    assert [e["after"] for e in edits] == [1, 1, 4, 2]
    for key, cut in (("loop", 0), ("resume", 5), ("again", 10)):
        folder = paths[key]
        report = read(folder / "outcome.json")
        result = report["runs"][0]
        assert result["exchanges"] == expected["exchanges"][cut:]
        assert result["series"] == {k: v[cut:] for k, v in expected["series"].items()}
        assert checkpoint(folder, 16)["state"] == expected["state"]
        assert report["checkpoints"][-1]["sha256"] == digest(expected["state"])
        if cut:
            assert (
                digest(checkpoint(folder, cut)["state"])
                == expected["exchanges"][cut - 1]["state_sha256"]
            )
    # Restore directly in an isolated process from just the state and locked providers.
    request = {"config": config["config"], "first": 5, "last": 16, "state": state}
    restored = call(cli.parent, task, request)
    assert restored["state"] == expected["state"]
    assert restored["exchanges"] == expected["exchanges"][5:]
    assert restored["series"] == {k: v[5:] for k, v in expected["series"].items()}
    verify_interval(task["plugin"], restored, 5, 16, saved)
    for path, value in [
        (("parameters", "counters", "fast/rate"), 0),
        (("parameters", "values", "fast/rate"), 2),
        (("parameters", "cursor"), 0),
        (("parameters", "version"), True),
        (("spent",), {}),
        (("assemblies",), {}),
        (("parameters", "schedule_sha256"), "wrong"),
        (("queue", "pending"), []),
        (("worlds", "fast", "cycles"), 0),
    ]:
        bad = deepcopy(request)
        slot = bad["state"]
        for name in path[:-1]:
            slot = slot[name]
        slot[path[-1]] = value
        try:
            call(cli.parent, task, bad)
        except ValueError as exc:
            assert any(
                msg in str(exc)
                for msg in (
                    "parameter snapshot",
                    "pending events",
                    "restore mismatch",
                    "incoherent environment checkpoint",
                )
            ), exc
        else:
            raise AssertionError(path)
    bad = deepcopy(restored)
    bad["exchanges"][0]["parameter_edit"]["draw_index"] = 0
    try:
        verify_interval(task["plugin"], bad, 5, 16, saved)
    except ValueError as exc:
        assert "parameter journal" in str(exc)
    else:
        raise AssertionError("accepted an altered receipt")
    # Reopen committed segments as a recovering coordinator. Even a freshly
    # sealed envelope must not authorize a different command position.
    cached = tmp / "cached"
    shutil.copytree(paths["loop"], cached)
    prior = read(cached / "outcome.json")
    recovery = dict(task, writer_policy={}, job=prior["campaign_id"])
    aid = prior["attempts"][0]["attempt_id"]
    assert execute_one(recovery, cached, None, None, cli.parent, aid) == prior
    envelope = read(cached / "5.json")
    envelope["body"]["state"]["parameters"]["cursor"] = 2
    envelope["sha256"] = digest(envelope["body"])
    (cached / "5.json").write_text(json.dumps(envelope))
    try:
        execute_one(recovery, cached, None, None, cli.parent, aid)
    except ValueError as exc:
        assert "parameter snapshot" in str(exc)
    else:
        raise AssertionError("accepted a resealed cursor change")
    for commands in (
        [command(1, True)],
        [command(3, 1), command(3, 3)],
        [command(4, 1, 9)],
        [command(17, 2)],
        [dict(command(2, 2), parameter="missing")],
    ):
        settings["commands"] = commands
        recipe.write_text(json.dumps(config))
        project("plan", manifest, fail=True)
    print("SYS09 final state", digest(expected["state"]))
