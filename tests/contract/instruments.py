"""MET01–02 committed prefixes, sealed observations and attempt-local work."""

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

CLI = Path(sys.argv[1]).resolve()
backend = sys.argv[2]
ROOT = Path(__file__).resolve().parents[2]
modules = CLI.parent / "project-runtime"
if not modules.is_dir():
    modules = CLI.parents[1] / "share/biosphere/project-runtime"
sys.path.insert(0, str(modules))
from biosphere import Client, ClientError

client = Client(CLI)
oracle = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())


def recipe(name, **edits):
    path = tmp / (name + ".yaml")
    source = (
        (ROOT / "examples" / path.name).read_text().replace("backend: cpu", "backend: " + backend)
    )
    for old, new in edits.items():
        assert old in source
        source = source.replace(old, new)
    path.write_text(source)
    return path


def refused(root, reason, replay=False):
    try:
        client.observe(root, replay=replay)
    except ClientError as exc:
        assert reason in str(exc), exc
    else:
        raise AssertionError(reason)


def verify(root):
    live = client.observe(root)
    assert live == client.observe(root, replay=True)
    assert live["backend"] == backend
    for a in live["attempts"]:
        cost = a["resources"]
        assert cost["host_peak_rss_bytes"] > 0 and cost["host_elapsed_ns"] > 0
        assert 0 <= cost["observer_ns"] + cost["writer_wait_ns"] <= cost["host_elapsed_ns"]
        if backend == "metal":
            assert cost["gpu_commands"] and cost["gpu_ns"] > 0 and not cost["gpu_untimed"], cost
            assert cost["device_peak_bytes"] > 0 and cost["upload_bytes"] > 0
        else:
            assert cost["device_status"] == "not_applicable" and cost["gpu_commands"] == 0
        work = a["activity"]
        if work["status"] == "valid":
            assert work["committed"] == work["accepted"] == work["attempted"] - work["rejected"]
            for key in ("attempted", "committed"):
                assert work[key + "_per_second"] == 1e9 * work[key] / cost["host_elapsed_ns"]
        for s in a["series"]:
            assert s["phase"] == "post_commit" and s["version"] == 1
            for i, item in enumerate(s["samples"]):
                t, end = item["window"]
                assert end == t + 1 and item["ordinal"] == i
                assert item["expected"] == 1
                if item["status"] == "valid":
                    assert item["actual_time"] == t and item["observed"] == item["fraction"] == 1
                    assert item["reason"] is None and math.isfinite(item["value"])
                else:
                    assert item["value"] is item["actual_time"] is None
                    assert item["reason"] and item["observed"] == item["fraction"] == 0
    return live["attempts"]


def values(a, idx=0):
    return [r["value"] for r in a["series"][idx]["samples"]]


def live_prefix():
    source = recipe(
        "gray-scott", **{"at: 16}": "at: 128}", "checkpoint_every: 4": "checkpoint_every: 1"}
    )
    root = tmp / "live"
    with subprocess.Popen([CLI, "run", source, root], stdout=subprocess.DEVNULL) as worker:
        deadline = time.monotonic() + 20
        while not list(root.glob("runs/*/attempts/1/output/1.manifest.json")):
            assert worker.poll() is None and time.monotonic() < deadline
            time.sleep(0.001)
        (prefix,) = client.observe(root)["attempts"]
        assert prefix["state"] == "pending" and prefix["activity"]["status"] == "missing"
        assert worker.wait(timeout=30) == 0
    (final,) = verify(root)
    for series, full in zip(prefix["series"], final["series"], strict=True):
        n = len(series["samples"])
        assert 2 <= n <= 129 and series == {**full, "samples": full["samples"][:n]}


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    life = tmp / "life"
    summary = client.run(recipe("life"), life)
    treatments = {r["run_id"]: r["treatment"] for r in summary["runs"]}
    for a in verify(life):
        assert a["series"][0]["units"] == "cells"
        assert values(a) == list(map(len, oracle[treatments[a["run_id"]]]))
        assert a["activity"]["attempted"] == 11 * 9 * 48
    fork = tmp / "fork"
    client.fork(life, ROOT / "examples/life-fork.json", fork)
    for a in verify(fork):
        assert a["branch"] and a["series"][0]["samples"][0]["window"] == [12, 13]
        assert a["activity"]["committed"] == 11 * 9 * 36
    field = tmp / "field"
    client.run(recipe("gray-scott"), field)
    (original,) = verify(field)
    assert original["activity"]["committed"] == 9 * 7 * 16
    for i in (0, 1):
        assert original["series"][i]["clock"] == "step"
        for tick, cells in oracle["field"].items():
            assert abs(values(original, i)[int(tick)] - cells[31][i]) < 1e-5
    sparse = tmp / "sparse"
    client.run(recipe("gray-scott", **{"snapshot_every: 1": "snapshot_every: 8"}), sparse)
    (reduced,) = verify(sparse)
    assert original["series"] == reduced["series"]
    child = tmp / "child"
    client.restore(field, 8, child)
    (restored,) = verify(child)
    assert restored["restore"]["tick"] == 8 and restored["prefix_sha256"]
    assert restored["activity"]["attempted"] == 9 * 7 * 8
    for i in (0, 1):
        assert values(restored, i) == values(original, i)
        assert [r["inherited"] for r in restored["series"][i]["samples"]] == [
            t < 8 for t in range(17)
        ]
    graph = tmp / "graph"
    client.run(recipe("hypergraph"), graph)
    (g,) = verify(graph)
    assert (g["activity"]["attempted"], g["activity"]["accepted"]) == (3, 2)
    growth = tmp / "growth"
    client.run(recipe("growth"), growth)
    (g,) = verify(growth)
    assert values(g) == [1, 2, 4, 8, 16, None] and g["right_censored"]
    assert g["series"][0]["samples"][-1]["reason"] == "edge_capacity"
    assert g["activity"]["attempted_batches"] == 5 and g["activity"]["committed_steps"] == 4
    assert g["activity"]["committed"] == 15
    if backend == "cpu":
        live_prefix()
        pressure = tmp / "pressure"
        p = subprocess.run(
            [CLI, "run", recipe("life"), pressure],
            capture_output=True,
            check=False,
            env={**os.environ, "BIOSPHERE_WRITER_POLICY": '{"limit_bytes":20000}'},
        )
        assert p.returncode == 1
        for a in verify(pressure):
            assert values(a) == [None] * 49 and a["activity"]["status"] == "protective_stop"
            assert a["activity"]["committed"] == 99 * a["activity"]["last"]
        # Replaying a corrupt segment fails even if committed measurements are intact.
        segment = next(field.glob("segments/*.parquet"))
        segment.write_bytes(b"corrupt")
        assert client.observe(field)["attempts"] == [original]
        refused(field, "segment", True)
        writer = next(graph.glob("runs/*/attempts/1/output/writer.json"))
        # Even if the local copy and outcome agree, independently check the counts.
        outcome = writer.parents[1] / "outcome.json"
        record = json.loads(outcome.read_bytes())
        record["writer"]["meter"]["attempted"] += 1
        outcome.write_text(json.dumps(record))
        writer.write_text(json.dumps(record["writer"]))
        refused(graph, "work differs")
        writer.write_text("{}")
        refused(graph, "writer receipt")
