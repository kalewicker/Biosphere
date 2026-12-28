"""SYS20. Independent client launches, shared journals and cross-client recovery."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / "examples"
MODULES = CLI.parent / "project-runtime"
ENGINE = CLI.with_name("seed-square")
if not MODULES.is_dir():
    MODULES = CLI.parents[1] / "share/biosphere/project-runtime"
    ENGINE = CLI.parents[1] / "libexec/biosphere/seed-square"
sys.path.insert(0, str(MODULES))
import biosphere

assert MODULES in Path(biosphere.__file__).parents
client = biosphere.Client()
assert client.executable == CLI


def cli(*args, code=0):
    p = subprocess.run([CLI, *args], check=False, capture_output=True, text=True, timeout=40)
    assert p.returncode == code, (args, p.returncode, p.stderr[:512])
    return p.stderr if code == 2 else p.stdout


def data(*args):
    return json.loads(cli(*args))


def read(path):
    return json.loads(path.read_bytes())


def rejected(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except (biosphere.ClientError, ValueError) as error:
        return str(error)
    raise AssertionError("accepted invalid request")


def settings(values):
    return [
        arg
        for key, value in reversed(values.items())
        for arg in ("--set", key + "=" + json.dumps(value, ensure_ascii=False))
    ]


def check_records(folder, plan):
    raw = client.journal(folder)
    assert raw == data("journal", folder)
    assert raw["jobs"] == plan["jobs"]
    assert raw["study_sha256"] == plan["study_sha256"]
    assert raw["overrides"] == plan["overrides"]
    logical = client.journal(folder, logical=True)
    assert logical == data("journal", folder, "--logical")
    assert len(logical["entries"]) == len(raw["entries"])
    for entry, row in zip(raw["entries"], logical["entries"], strict=True):
        attempt = folder / "runs" / row["run_id"] / "attempts" / str(row["ordinal"])
        start = read(attempt / "execution.json")
        end = read(attempt / "outcome.json")
        assert entry == {
            "execution": start,
            "outcome": end,
            "selected": end["state"] == "completed",
        }
        assert start["attempt_id"] == end["attempt_id"]
        assert start["wall_seconds"] == row["wall_seconds"]
        for field in ("run_id", "ordinal", "binary_sha256", "seed", "state", "code", "reason"):
            assert row[field] == end[field]
        assert row["selected"] == entry["selected"]
        assert row.get("value") == end.get("value")
    return raw, logical


def standalone(tmp):
    cases = [
        (
            "life",
            EX / "life.yaml",
            {"/replication/seeds": [17, 19], "/model/parameters/width": 13},
            None,
        ),
        ("field", EX / "gray-scott.yaml", {"/model/parameters/feed": 0.032}, None),
        ("stop", EX / "growth.yaml", {"/model/parameters/edge_cap": 18}, None),
        ("retry", EX / "acceptance/E01/study.yaml", {"/replication/seeds": [0, 2, 4]}, ENGINE),
    ]
    for name, path, edits, engine in cases:
        recipe = tmp / (name + " with spaces.yaml")
        shutil.copy(path, recipe)
        args = settings(edits)
        client.validate(recipe, overrides=edits)
        plan = client.plan(recipe, overrides=edits)
        assert plan == data("plan", recipe, "--dry-run", *args)
        left = tmp / (name + " Python")
        right = tmp / (name + " CLI")
        report = client.run(recipe, left, overrides=edits, engine=engine)
        cli(
            "run",
            recipe,
            right,
            *args,
            *(["--engine", engine] if engine else []),
            code=int(name == "stop"),
        )
        assert report == read(left / "reports/summary.json")
        a, first = check_records(left, plan)
        b, second = check_records(right, plan)
        assert a["campaign_id"] != b["campaign_id"] and first == second
        assert [r["run_id"] for r in report["runs"]] == [j["run_id"] for j in plan["jobs"]]
        if name == "retry":
            assert [r["ordinal"] for r in first["entries"]] == [1, 1, 2, 1]
            assert first["entries"][1]["reason"] == "worker_signal"
            assert not client.progress(left)["available"]
        if name == "stop":
            assert report["stopped"] == 1
            assert client.restore(left, "latest", tmp / "extended", edge_cap=40)["completed"] == 1
        run = plan["jobs"][0]["run_id"]
        assert client.query(right, 0, 2, run=run, selected=True) == data(
            "query", right, "0", "2", "--selected", "--run", run
        )
        recipe.unlink()
        shutil.rmtree(right / "reports")
        (right / "catalog.sqlite").unlink()
        assert client.journal(right) == b and not (right / "catalog.sqlite").exists()
        assert not (right / "reports").exists()
        rebuilt = client.reindex(right)
        assert rebuilt["runs"] == report["runs"]
        if name != "stop":
            assert client.resume(right, engine=engine) == rebuilt
        assert check_records(right, plan) == (b, second)
    # Journal reads must detect damage even if the summary is intact.
    outcome = next(right.glob("runs/*/attempts/1/execution.json"))
    outcome.write_text(json.dumps({**read(outcome), "seed": 99}))
    assert "identity mismatch" in rejected(client.journal, right)
    assert "identity mismatch" in cli("journal", right, code=2)


def project(tmp):
    recipe = tmp / "study.yaml"
    shutil.copy(EX / "life.yaml", recipe)
    edits = {"/replication/seeds": [17, 19], "/model/parameters/width": 13}
    doc = read(EX / "project.json")
    doc["tasks"] = [{"id": "one", "kind": "study", "recipe": recipe.name, "overrides": edits}]
    manifest = tmp / "manifest.json"
    manifest.write_text(json.dumps(doc))
    key = "mixed/one"
    plans = []
    for python_first in (True, False):
        root = tmp / str(python_first)
        lab = client.project(root)
        preview = lab.preview(manifest)
        assert preview == data("project", "plan", manifest)
        task = preview["tasks"][0]
        assert "input" not in task and "engine" not in task
        assert task["jobs"] == client.plan(recipe, overrides=edits)["jobs"]
        if python_first:
            status = lab.submit(manifest)
            assert data("project", "submit", root, manifest) == status
            finished = data("project", "run", root)
        else:
            status = data("project", "submit", root, manifest)
            assert lab.submit(manifest) == status
            finished = lab.run()
        assert lab.report(rebuild=True) == finished == data("project", "report", root)
        assert lab.inspect(key) == data("project", "inspect", root, key)
        journal = lab.journal()
        assert journal == data("project", "journal", root)
        head = ""
        for i, event in enumerate(journal["events"], 1):
            assert event["seq"] == i
            encoded = json.dumps([head, event["data"]], separators=(",", ":")).encode()
            head = hashlib.sha256(encoded).hexdigest()
            assert event["checksum"] == head
        assert head == journal["head"] == finished["head"]
        events = [json.loads(e["data"]) for e in journal["events"]]
        assert [e["op"] for e in events] == ["submit", "start", "finish"]
        assert events[0]["plan"]["tasks"][0]["overrides"] == edits
        plans.append(events[0]["plan"])
        assert events[1]["attempt"] == finished["tasks"][key]["selected"]
        assert events[2]["outcome"]["state"] == "completed"
    assert plans[0] == plans[1]
    with closing(sqlite3.connect(root / "journal.sqlite")) as db, db:
        db.execute("UPDATE events SET data='{}' WHERE seq=2")
    assert "broken journal" in rejected(lab.journal)
    assert "broken journal" in cli("project", "journal", root, code=2)


def branches(tmp):
    life = tmp / "reference"
    fork = tmp / "intervention"
    client.run(EX / "life.yaml", life)
    assert client.fork(life, EX / "life-fork.json", fork)["completed"] == 3
    assert client.journal(fork) == data("journal", fork)
    assert client.replay(fork, tmp / "replayed")["replay_verified"]

    parent = tmp / "walk"
    engine = EX / "live/stateful.py"
    overrides = {"/model/parameters/delay_ms": 0, "/model/parameters/steps": 8}
    first = client.run(EX / "live/stateful.yaml", parent, overrides=overrides, engine=engine)
    current = client.inspect(parent, 4)
    assert current == data("inspect", parent, "4")
    patch = {"field": "position", "expected": current[0]["view"]["fields"]["position"], "delta": 3}
    child = tmp / "walk child"
    result = client.restore(parent, 4, child, engine=engine, patch=patch)
    assert result["runs"][0]["value"] == first["runs"][0]["value"] + 3
    assert client.journal(child)["entries"][0]["outcome"]["command"]["patch"] == patch
    assert client.progress(child) == data("progress", child)


def invalid(tmp):
    recipe = EX / "life.yaml"
    dest = tmp / "invalid"
    for edits in (
        {"/replication/seeds": [1, 1]},
        {"/model/parameters/width": "13"},
        {"/replication/seeds": [17], "/replication/seeds/0": 1},
        {"/model/parameters/boundary": "periodic"},
    ):
        reason = rejected(client.run, recipe, dest, overrides=edits)
        assert reason == cli("run", recipe, dest, *settings(edits), code=2).strip()
        assert not dest.exists()
    rejected(client.plan, recipe, overrides={"/model/parameters/width": float("nan")})
    edits = {"/model/parameters/fault": "界" * 12000}
    external = EX / "acceptance/E01/study.yaml"
    assert client.plan(external, overrides=edits) == data("plan", external, *settings(edits))


with TemporaryDirectory() as folder:
    base = Path(folder)
    (base / "python3").symlink_to(sys.executable)
    os.environ["PATH"] = str(base) + os.pathsep + os.environ["PATH"]
    os.chdir(base)
    standalone(base)
    project(base)
    branches(base)
    invalid(base)
