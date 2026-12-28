"""SYS21. Installed Level 6 workers, exact exchange, rollback and continuation."""

import json
import random
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, timeout=50, check=False
    )
    assert p.returncode == code, (args, p.returncode, p.stderr, p.stdout[-1200:])
    return p.stderr if code == 2 else json.loads(p.stdout)


def trajectory(root, key="loop"):
    return call("inspect", root, "water/" + key)["attempts"][0]["report"]["runs"][0]


def execute(label, code=0):
    root = tmp / label
    call("submit", root, project)
    result = call("run", root, code=code)["tasks"]["water/loop"]["attempts"][0]
    return root, result, root / "attempts" / result["id"] / "result"


def state(out, tick):
    return json.loads((out / f"{tick}.json").read_bytes())["body"]["state"]


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    cli = tmp / "bin/biosphere"
    base = tmp / "share/biosphere/examples/live"
    project = base / "hybrid.json"
    worker = base / "stateful.py"
    original = worker.read_text()
    manifest = base / "ports.json"
    spec = call("discover", manifest, "--kind", "process", "--capability", "ports")[0]
    assert spec["level"] == 6 and spec["id"] == "water.walk"
    plan = call("plan", project)["tasks"][0]
    assert plan["plugin"]["providers"]["process/slow"] == spec
    root, _, _ = execute("hybrid")
    full = trajectory(root)
    assert len(full["exchanges"]) == 24
    assert full["inventory"] == {"start": {"water": "15"}, "end": {"water": "15"}}
    assert trajectory(root, "suffix")["exchanges"] == full["exchanges"][5:]
    local = tmp / "local"
    call("submit", local, tmp / "share/biosphere/sdk-templates/environment/project.json")
    call("run", local)
    oracle = trajectory(local)
    rng = random.Random(17)
    position = cycles = 0
    for event, reference in zip(full["exchanges"], oracle["exchanges"], strict=True):
        for key in ("tick", "clocks", "events", "signals", "transfers"):
            assert event[key] == reference[key]
        if reference["ports"]["slow/cycles"] > cycles:
            position += rng.choice((-1, 1))
            cycles += 1
        assert event["ports"] == {**reference["ports"], "slow/position": position}
    assert cycles == 7
    doc = json.loads(project.read_bytes())
    recipe = base / "hybrid-recipe.json"
    config = json.loads(recipe.read_bytes())
    config.update(stop=4, checkpoint_every=1)
    recipe.write_text(json.dumps(config))
    doc["tasks"][1]["step"] = 1
    project.write_text(json.dumps(doc))
    _, _, clean = execute("clean")
    assert state(clean, 1)["ports"] == full["exchanges"][0]["ports"]
    assert all(row["accepted"] != "0" for row in full["exchanges"][1]["transfers"])

    # Lose a proposal after both pumps have been allocated water. Only the
    # first attempt loses its response. The child must start from tick one.
    doc["tasks"][1]["step"] = "latest"
    project.write_text(json.dumps(doc))
    marker = tmp / "status.json"
    worker.write_text(
        original.replace(
            "        send(channel, reply)\n\n\ndef run",
            f"""
        if tick==2 and kind=="settle" and not Path({str(marker)!r}).exists():
            query=receive(stream)
            require(query==dict(frame,kind="status"))
            Path({str(marker)!r}).write_text(json.dumps(query))
        send(channel, reply)


def run""",
        )
    )
    failed, attempt, out = execute("miss", 1)
    assert "slow missed settle barrier at tick 2" in attempt["reason"], attempt
    assert json.loads(marker.read_bytes())["attempt_id"] == attempt["id"]
    assert attempt["latest_common_step"] == 1
    assert state(out, 1) == state(clean, 1)
    assert not (out / "2.json").exists()
    assert trajectory(failed)["exchanges"] is None
    assert (
        trajectory(failed, "suffix")["exchanges"]
        == trajectory(tmp / "clean", "suffix")["exchanges"]
    )
    with closing(sqlite3.connect(failed / "catalog.sqlite")) as db:
        for table in ("transfers", "exchanges"):
            assert db.execute(
                f"SELECT COUNT(*) FROM {table} WHERE attempt=?", (attempt["id"],)
            ).fetchone() == (0,)

    doc["tasks"].pop()
    project.write_text(json.dumps(doc))
    for label, injection, reason in [
        ("stale", 'reply["tick"]-=1', "invalid external barrier reply"),
        ("digest", 'reply["sha256"]="0"*64', "invalid external candidate"),
        ("duplicate", "send(channel, reply)", "unexpected external data"),
        ("oversize", 'channel.sendall((4097).to_bytes(4,"big"))', "invalid external frame size"),
        ("exit", "sys.exit(0)", "external port disconnected"),
        ("imbalance", 'ports["tank"]="1"', "coupler did not apply exact settlement"),
        ("type", 'ports["hungry"]=1', "invalid Boolean signal"),
    ]:
        hook = (
            "        last = frame"
            if label not in ("imbalance", "type")
            else "        data = canonical("
        )
        assert original.count(hook) == 1
        worker.write_text(
            original.replace(
                hook,
                '        if tick==2 and kind=="settle":\n            ' + injection + "\n" + hook,
            )
        )
        _, attempt, out = execute(label, 1)
        assert reason in attempt["reason"], attempt
        assert state(out, 1) == state(clean, 1) and not (out / "2.json").exists()
    # Both processes advance at tick four. The fast worker has prepared
    # its update before the slow worker dies. Tick three is tentative too.
    nodes = doc["tasks"][0]["plugin"]["environment"]
    nodes["fast"] = {"process": {"id": "water.walk"}, "period": 2}
    nodes["slow"]["period"] = 2
    config["config"]["fast"] = {"seed": 23, "rate": 2}
    config["checkpoint_every"] = 2
    recipe.write_text(json.dumps(config))
    project.write_text(json.dumps(doc))
    worker.write_text(original)
    _, _, reference = execute("pair")
    prepared = tmp / "prepared"
    worker.write_text(
        original.replace(
            "        last = frame",
            f"""
        if tick==4 and kind=="advance":
            if job["node"]=="fast":
                Path({str(prepared)!r}).write_bytes(data)
            else:
                sys.exit(1)
        last = frame""",
        )
    )
    _, attempt, out = execute("pair-abort", 1)
    assert "external port disconnected" in attempt["reason"], attempt
    assert json.loads(prepared.read_bytes()) == state(reference, 4)["worlds"]["fast"]
    assert attempt["latest_common_step"] == 2 and state(out, 2) == state(reference, 2)
    assert not any((out / f"{tick}.json").exists() for tick in (3, 4))

    worker.write_text(
        original.replace('dict(hello, kind="ready")', 'dict(hello, kind="ready",level=5)')
    )
    assert "invalid Level 6 handshake" in call("plan", project, code=2)
    worker.write_text(original)
    data = json.loads(manifest.read_bytes())
    data["ports"]["inputs"]["inlet"]["unit"] = "other"
    manifest.write_text(json.dumps(data))
    assert "type or unit mismatch" in call("plan", project, code=2)
