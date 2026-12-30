"""Install the native examples, then cross the process boundary with partial states."""

import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(request, previous=None, fail=False):
    path = tmp / "request.json"
    path.write_text(json.dumps(request))
    cmd = [cli, "substrate", path]
    if previous is not None:
        saved = tmp / "previous.json"
        saved.write_text(json.dumps(previous))
        cmd.append(saved)
    run = subprocess.run(cmd, check=False, capture_output=True, timeout=10)
    if fail:
        assert run.returncode == 2 and not run.stdout, run
        return None
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


with TemporaryDirectory() as root:
    tmp = Path(root)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    examples = tmp / "share/biosphere/examples"
    copy = json.loads((examples / "vm-copy.json").read_bytes())
    commit = json.loads((examples / "vm-commit.json").read_bytes())
    paused = call(copy)
    assert paused["status"] == "quota" and "child" not in paused
    assert paused["checkpoint"]["body"]["draft"] == copy["initial"]["tape"]
    child = call(commit, paused)
    assert child == call({**copy, "quantum": 5})
    new = child["child"]["checkpoint"]["body"]
    assert new["tape"] == copy["initial"]["tape"] and new["id"] != "founder"
    stopped = call(commit, child)
    assert stopped["status"] == "halted" and "child" not in stopped
    paused["checkpoint"]["body"]["draft"][0] = 42
    call(commit, paused, fail=True)
    copy["initial"]["code"][0]["operand"] = 256
    call(copy, fail=True)
    copy["initial"]["code"][0]["operand"] = 4
    assert call(copy)["status"] == "tape_fault"
    doc = json.loads((examples / "sparse-neural.json").read_bytes())
    result = call(doc)
    assert result["activity"] == [[0, 0.5], [-0.5, 0]]
    first = call({**doc, "steps": doc["steps"][:1]})
    second = call({"kind": "neural", "steps": doc["steps"][1:]}, first)
    assert second["checkpoint"] == result["checkpoint"]
    assert first["checkpoint"]["body"]["edges"][1]["weight"] == 0.55
    first_edge = doc["initial"]["edges"][0]
    first_edge["delay"] = 2
    doc["steps"] = [{"input": [0, 0]}]
    pending = call(doc)
    next_step = {"kind": "neural", "steps": doc["steps"] * 2}
    assert call(next_step, pending)["activity"] == [[0, 0], [0, 0.5]]
    edit = {
        "remove_edges": [10],
        "remove_units": [],
        "units": [],
        "edges": [{**first_edge, "id": 21}],
    }
    pruned = call({**next_step, "edit": edit}, pending)
    assert pruned["cancelled"] == 1 and pruned["activity"] == [[0, 0], [0, 0]]
    call({**next_step, "edit": edit}, pruned, fail=True)
    call(commit, pending, fail=True)

    # A full-width program must reach slot 255 without silently wrapping the PC.
    program = [{"op": 3, "operand": i} for i in range(255)] + [{"op": 0, "operand": 0}]
    initial = {"id": "full", "budget": 256, "tape": [0], "code": program}
    prefix = call({"kind": "vm", "initial": initial, "inbox": [], "quantum": 255})
    assert prefix["checkpoint"]["body"]["pc"] == 255
    assert call(commit, prefix)["status"] == "halted"
    initial["code"].append({"op": 0, "operand": 0})
    call({"kind": "vm", "initial": initial, "inbox": [], "quantum": 255}, fail=True)

    # A blocked receive spends no instruction. Resume through both conditional
    # branches and retain the correct channel and event across quantum sizes.
    initial["code"] = [
        {"op": op, "operand": arg}
        for op, arg in [(9, 0), (6, 4), (4, 255), (5, 5), (3, 42), (10, 3), (0, 0)]
    ]
    waiting = call({"kind": "vm", "initial": initial, "inbox": [], "quantum": 2})
    assert waiting["status"] == "waiting" and waiting["checkpoint"]["body"]["used"] == 0
    for value, expected, used in [(0, 42, 4), (12, 243, 5)]:
        once = call({"kind": "vm", "inbox": [value], "quantum": 10}, waiting)
        partial = call({"kind": "vm", "inbox": [value], "quantum": 1}, waiting)
        for _ in range(used - 1):
            partial = call(commit, partial)
        assert partial == once and once["message"]["value"] == expected
        assert once["message"]["channel"] == 3 and once["checkpoint"]["body"]["used"] == used
        assert "message" not in call(commit, once)

    # Changing the maximum delay resizes the history ring. An old impulse
    # survives twice across slot remapping, an added edge has no past inputs.
    wider = {
        "remove_edges": [],
        "remove_units": [],
        "units": [],
        "edges": [{**first_edge, "id": 21, "delay": 5}],
    }
    expanded = call({"kind": "neural", "edit": wider, "steps": doc["steps"]}, pending)
    narrower = {"remove_edges": [21], "remove_units": [], "units": [], "edges": []}
    contracted = call({"kind": "neural", "edit": narrower, "steps": doc["steps"]}, expanded)
    assert contracted["cancelled"] == 1 and contracted["activity"] == [[0, 0.5]]
    assert len(contracted["checkpoint"]["body"]["history"]) == 6

    particles = json.loads((examples / "particles.json").read_bytes())
    full = call(particles)
    assert full["estimate"] == {
        "pair_capacity": 3,
        "pair_checks_upper_bound": 36,
        "recorded_positions": 39,
        "bond_visits": 0,
    }
    assert full["frames"][0]["pairs"] == 1
    assert math.isclose(full["frames"][1]["positions"][0][0], 0.11)
    assert math.isclose(full["frames"][1]["positions"][1][0], 9.89)
    left = call(dict(particles, steps=5))
    right = call({"kind": "particle", "steps": 7}, left)
    assert left["frames"][:-1] + right["frames"] == full["frames"]
    assert right["checkpoint"] == full["checkpoint"]
    left["checkpoint"]["body"]["world"]["periodic"] = False
    call({"kind": "particle", "steps": 1}, left, fail=True)
    silent = call(json.loads((examples / "particles-null.json").read_bytes()))
    assert all(f["positions"] == silent["frames"][0]["positions"] for f in silent["frames"])
    call(json.loads((examples / "particles-invalid.json").read_bytes()), fail=True)
    particles["initial"]["bonds"] = [{"a": 1, "b": 3, "rest": 1, "stiffness": 0.1}]
    coupled = call(particles)
    assert coupled["estimate"]["bond_visits"] == 12
    assert coupled["frames"][1]["positions"][2] != [5, 4]
    particles["initial"]["bodies"][1]["id"] = 1
    call(particles, fail=True)
    if "--qt" in sys.argv:
        sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
        from PySide6.QtWidgets import QApplication

        from runtime.particle_window import Particles

        app = QApplication([])
        view = Particles(cli.parent)
        view.show()
        view.demo()
        assert view.data == full
        view.tick.setValue(12)
        view.body.setCurrentIndex(1)
        app.processEvents()
        assert "9.558142" in view.info.text() and not view.canvas.grab().isNull()
        view.demo(True)
        assert view.data == silent and view.tick.value() == 0
        view.load(examples / "particles-invalid.json")
        assert "budget exceeded" in view.info.text() and view.data == silent
        view.close()
