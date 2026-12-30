"""Installed search, frozen cohort selection and native evidence replay."""

import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def project(*args, code=0):
    proc = subprocess.run(
        [cli, "project", *args], text=True, capture_output=True, timeout=60, check=False
    )
    assert proc.returncode == code, (args, proc.stderr, proc.stdout[-500:])
    return proc.stderr if code == 2 else json.loads(proc.stdout)


def refuse(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def feedback(p):
    i = p["ordinal"]
    return {
        "id": p["id"],
        "outcomes": {"quality": i, "x": [0, 1, 3, 0.5][i % 4]},
        "validity": {"valid": True},
        "uncertainty": {},
        "costs": {"ticks": 5},
        "evidence": ["obs-" + str(i)],
    }


def exercise(spec):
    direct = Search(spec)
    resumed = Search(spec)
    prior = []
    while not direct.stop:
        batch = direct.propose(1024, ctx)
        rows = list(map(feedback, batch))
        decision = direct.observe(rows)
        assert resumed.propose(1, ctx) == batch[:1]
        resumed.observe(rows[:1])
        resumed = Search.restore_state(json.loads(json.dumps(resumed.save_state(), sort_keys=True)))
        assert resumed.propose(1024, ctx) == batch[1:]
        assert resumed.pending() == batch[1:]
        resumed = Search.restore_state(resumed.save_state())
        assert resumed.propose(1, ctx) == []
        resumed.observe(rows[::-1] + rows)
        assert resumed.save_state() == direct.save_state()
        if spec["method"] == "evolutionary":
            assert decision["parents"] == [p["id"] for p in batch[::-1][:2]]
            if batch[0]["cohort"]:
                for i, p in enumerate(batch):
                    parent = prior[::-1][i % 2]
                    assert p["parent"] == parent["id"]
                    assert [k for k, v in p["values"].items() if v != parent["values"][k]] == [
                        p["mutation"]
                    ]
        elif spec["method"] == "novelty":
            first = batch[0]["id"]
            assert len(set(decision["neighbors"][first])) == 2
            assert decision["scores"][first] == (2 if not batch[0]["cohort"] else 0.5)
        prior = batch
    state = direct.save_state()
    assert state["stop"] == "exhausted"
    assert Search.restore_state(state, state["sha256"]).save_state() == state
    refuse(Search.restore_state, state, "bad")
    corrupt = deepcopy(state)
    corrupt["rounds"][0]["decision"]["ranking"].reverse()
    del corrupt["sha256"]
    corrupt["sha256"] = digest(corrupt)
    refuse(Search.restore_state, corrupt)
    return state


def archive_contract(build, descriptor):
    def row(key, x, quality=10):
        result = feedback({"ordinal": 0, "id": key})
        result["outcomes"] = {"x": x, "quality": quality}
        return result

    batches = [
        [row("z", 0), row("b", 0.5), row("c", 1)],
        [row("a", 0.1), row("outside", 1.1, 42), row("bad", 0, 50)],
    ]
    batches[1][-1]["validity"]["valid"] = False
    policy = {"descriptor": descriptor, "bins": {"x": [0, 0.5, 1]}, "model": None}
    root = build(policy, "quality", batches)
    assert root == build(policy, "quality", [batch[::-1] for batch in batches])
    assert [c["id"] for c in root["champions"]] == ["a", "b"]
    assert root["members"]["c"]["cell"] == [1]
    assert root["members"]["outside"]["excluded"] == "outside_bins"
    assert root["members"]["bad"]["excluded"] == "invalid"
    assert root["replacements"][-1]["displaced"]["id"] == "z"
    refuse(build, policy, "quality", batches + [batches[0]])
    refuse(build, policy, "quality", batches, root)
    revised = deepcopy(policy)
    revised["descriptor"]["version"] = "v2"
    child = build(revised, "quality", batches, root)
    assert child["parent"] == root["id"] and child["change"]["retained"] == ["a", "b"]
    revised["descriptor"]["training"]["high"]["x"] = 2
    rescaled = build(revised, "quality", batches, child)
    assert rescaled["change"] == {"entered": ["outside"], "left": ["b"], "retained": ["a"]}
    revised["bins"]["x"] = [0, 1]
    merged = build(revised, "quality", batches, rescaled)
    assert merged["change"]["left"] == ["a"]
    revised["model"] = {
        "version": "linear1",
        "training_ids": ["train"],
        "features": {"x": {"weights": {"x": 2}, "bias": 0}},
    }
    projected = build(revised, "quality", batches, merged)
    assert projected["champions"][0]["id"] == "a"
    revised["model"]["features"]["x"]["weights"]["x"] = 1
    refit = build(revised, "quality", batches, projected)
    assert refit["champions"][0]["id"] == "outside"
    assert len({a["id"] for a in (root, child, rescaled, merged, projected, refit)}) == 6
    assert root == build(policy, "quality", batches)
    refuse(build, revised, "quality", batches[:1], root)
    root["members"]["a"]["score"] = 999
    refuse(build, revised, "quality", batches, root)


def project_archives(root, tmp, second, final):
    initial = project("search-archive", root)
    assert (
        initial["replacements"]
        == second["decision"]["replacements"] + final["decision"]["replacements"]
    )
    first = initial["id"]
    file = tmp / "definition.json"
    definition = deepcopy(initial["definition"])
    definition["bins"] = {"center_u": [0, 0.1]}
    file.write_text(json.dumps(definition))
    assert "parent" in project("search-archive", root, "--definition", file, code=2)
    assert "unknown" in project(
        "search-archive", root, "--definition", file, "--parent", "absent", code=2
    )
    args = ("search-archive", root, "--definition", file, "--parent", first)
    empty = project(*args)
    assert empty["parent"] == first and not empty["champions"]
    assert len(empty["members"]) == 8
    assert empty["change"]["left"] == sorted(c["id"] for c in initial["champions"])
    before = project("status", root)
    assert len(before["cohort_times_ns"]) == 2
    assert [a["id"] for a in before["search_archives"]] == [first, empty["id"]]
    assert project(*args) == empty
    file.unlink()
    assert project("search-archive", root, "--id", first) == initial
    assert project("search-archive", root, "--id", empty["id"]) == empty
    assert project("advance", root) == final
    assert project("status", root) == before


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from discovery.cells import build
    from discovery.search import Search
    from runtime.plan import digest

    ctx = {"model": "test"}
    base = {"count": 8, "cohort": 4, "seed": 11, "objective": "quality"}
    grid = dict(
        base,
        method="grid",
        count=24,
        cohort=5,
        axes={"z": [5, 6], "a": [1, 2, 3], "b": [1, 2, 3, 4]},
    )
    cells = [p["values"] for r in exercise(grid)["rounds"] for p in r["proposals"]]
    assert len(cells) == 24 and cells[1] == {"a": 1, "b": 1, "z": 6}
    refuse(Search, dict(grid, axes={"x": [9, 9.0]}, count=2, cohort=2))
    axes = {"a": {"kind": "linear", "min": 0, "max": 1}, "b": {"kind": "log", "min": 1, "max": 100}}
    latin = dict(base, axes=axes, method="latin")
    points = [p["values"] for r in exercise(latin)["rounds"] for p in r["proposals"]]
    assert sorted(int(p["a"] * 8) for p in points) == list(range(8))
    assert sorted(int(math.log10(p["b"]) * 4) for p in points) == list(range(8))
    mixed = dict(axes, c={"kind": "categorical", "values": ["yes", "no"]})
    refuse(Search, dict(latin, axes=mixed))
    random = dict(base, axes=mixed, method="random")
    exercise(random)
    for method in ("latin", "random"):
        assert [p["values"]["a"] for p in Search(dict(latin, method=method)).propose(4, ctx)] == [
            p["values"]["a"]
            for p in Search(dict(latin, method=method, axes={"a": axes["a"]})).propose(4, ctx)
        ]
    evo = dict(random, method="evolutionary", parents=2)
    exercise(evo)
    descriptor = {
        "version": "v1",
        "training": {"low": {"x": 0, "constant": 2}, "high": {"x": 1, "constant": 2}},
    }
    novelty = dict(evo, method="novelty", count=6, cohort=3, k=2, descriptor=descriptor)
    archive_contract(build, descriptor)
    exercise(novelty)
    curiosity = dict(evo, method="curiosity", descriptor=descriptor, tolerance=0.1)
    exercise(curiosity)
    refuse(Search, dict(curiosity, tolerance=-1))
    qd = dict(evo, method="quality_diversity", descriptor=descriptor, bins={"x": [0, 0.5, 1]})
    state = exercise(qd)
    assert state["scale"]["inactive"] == ["constant"]
    assert [c["score"] for c in state["champions"]] == [4, 7]
    assert state["rounds"][1]["decision"]["replacements"][-1]["displaced"]
    engine = Search(qd)
    batch = engine.propose(4, ctx)
    rows = list(map(feedback, batch))
    batch[0]["values"].clear()
    assert engine.pending()[0]["values"]
    refuse(engine.propose, 1, {})
    before = engine.save_state()
    refuse(engine.observe, [rows[0], dict(rows[1], id="foreign")])
    refuse(engine.observe, [dict(rows[0], costs={"ticks": -1})])
    assert engine.save_state() == before
    rows[0]["validity"]["valid"] = False
    engine.observe(rows[:1])
    rows[0]["validity"]["valid"] = True
    refuse(engine.observe, rows)
    rows[1]["outcomes"]["quality"] = 3
    d = engine.observe(rows[1:])
    assert d["parents"] == [min(rows[1]["id"], rows[3]["id"])]
    assert sorted(d["excluded"].values()) == ["invalid", "outside_bins"]
    assert d["stop"] == "insufficient_parents"
    engine = Search(novelty)
    rows = list(map(feedback, engine.propose(3, ctx)))
    del rows[0]["outcomes"]["x"]
    assert engine.observe(rows)["excluded"][rows[0]["id"]] == "incomplete_descriptor"

    examples = tmp / "share/biosphere/examples"
    manifest = examples / "design.json"
    design = json.loads(manifest.read_text())
    design["design"]["method"] = "latin"
    del design["design"]["axes"]["/model/parameters/width"]
    manifest.write_text(json.dumps(design))
    tasks = project("plan", manifest)["tasks"]
    assert len(tasks) == 6 and all(t["proposal"]["method"] == "latin" for t in tasks)
    assert sorted(
        int((t["overrides"]["/model/parameters/feed"] - 0.02) / 0.03 * 6) for t in tasks
    ) == list(range(6))

    config = examples / "search.json"
    root = tmp / "experiment"
    preview = project("search", root, config, "--preview")
    assert not root.exists()
    assert project("search", root, config) == preview
    stopped = tmp / "stopped"
    project("search", stopped, config)
    before = project("status", stopped)["search_budget"]
    assert before["totals"]["held_ms"] == before["totals"]["reserved_ms"] == 120000
    project("run", stopped, "--limit", "1", code=1)
    partial = project("status", stopped)["search_budget"]
    assert partial["totals"]["held_ms"] == 90000
    halted = project("stop-search", stopped)
    assert halted == project("stop-search", stopped)
    costs = halted["search_budget"]
    assert costs["stop_ns"] and costs["totals"]["held_ms"] == 0
    assert costs["totals"]["attempt_bytes"] > 0 and costs["totals"]["disk_reserved_mib"] == 64
    assert costs["totals"]["spent_ms"] == partial["totals"]["spent_ms"]
    (completed,) = [t for t in halted["tasks"].values() if t["state"] == "completed"]
    report = project("inspect", stopped, completed["key"])["attempts"][0]["report"]
    assert costs["totals"]["spent_ms"] == sum(a["elapsed_ms"] for a in report["attempts"])
    assert sum(t["state"] == "cancelled" for t in halted["tasks"].values()) == 3
    assert project("resume", stopped, code=1)["search_budget"] == costs
    closed = project("advance", stopped)
    assert closed["stop"] == "operator" and not closed["next"] and len(closed["results"]) == 4
    assert closed == project("advance", stopped)
    late_stop = tmp / "stop_after_selection"
    project("search", late_stop, config)
    project("run", late_stop)
    selected = project("advance", late_stop)
    assert selected["next"]
    project("stop-search", late_stop)
    terminal = project("advance", late_stop)
    assert terminal["stop"] == "operator" and terminal == project("advance", late_stop)
    assert project("status", late_stop)["looks"][1] == selected
    budget = tmp / "bounded"
    limited = json.loads(config.read_text())
    limited["limits"]["disk_mib"] = 64
    config.write_text(json.dumps(limited))
    project("search", budget, config)
    project("run", budget)
    blocked = project("advance", budget)
    assert blocked["stop"] == "disk_budget" and len(blocked["results"]) == 4
    assert project("advance", budget) == blocked
    assert len(project("status", budget)["tasks"]) == 4
    # Use actual Gray–Scott observations as reachable goals in a separate project.
    goal_project = tmp / "goals"
    doc = deepcopy(limited)
    doc["limits"]["disk_mib"] = 512
    settings = doc["search"]
    del settings["bins"]
    settings.update(method="curiosity", tolerance=0.05, count=4, cohort=2)
    settings["descriptor"]["training"] = {r["id"]: r["outcomes"] for r in blocked["results"]}
    config.write_text(json.dumps(doc))
    project("search", goal_project, config)
    project("run", goal_project)
    proposed = project("advance", goal_project)
    goal = proposed["decision"]["next_target"]
    assert goal["id"] in settings["descriptor"]["training"]
    assert all(p["target"] == goal for p in proposed["next"])
    project("run", goal_project)
    assessed = project("advance", goal_project)
    assert assessed["stop"] == "exhausted" and len(assessed["decision"]["attempts"]) == 2
    assert project("advance", goal_project) == assessed

    for model, axis, value, objective in (
        ("life", "width", 12, "live_cells"),
        ("hypergraph", "edge_cap", 129, "live_edges"),
    ):
        single = json.loads(config.read_text())
        single["recipe"] = model + ".yaml"
        single["search"] = {
            "method": "grid",
            "objective": objective,
            "seed": 4,
            "count": 1,
            "cohort": 1,
            "axes": {"/model/parameters/" + axis: [value]},
        }
        config.write_text(json.dumps(single))
        target = tmp / model
        project("search", target, config)
        project("run", target)
        row = project("advance", target)["results"][0]
        assert row["outcomes"][objective] >= 0
        if model == "life":
            assert row["costs"]["runs"] > 1 and objective in row["uncertainty"]
    config.unlink()
    (examples / "gray-scott.yaml").unlink()
    project("run", root, "--limit", "2", code=1)
    assert "finish the current" in project("advance", root, code=2)
    assert "terminal" in project("search-archive", root, code=2)
    project("resume", root)
    second = project("advance", root)
    assert len(second["next"]) == 4 and not second["stop"]
    assert all(p["parent"] == second["decision"]["ranking"][0] for p in second["next"])
    assert {p["id"] for p in preview["decision"]["next"]} == {r["id"] for r in second["results"]}
    assert all(
        second["decision"]["scores"][k]
        == next(r["outcomes"]["center_v"] for r in second["results"] if r["id"] == k)
        for k in second["decision"]["ranking"]
    )
    project("run", root)
    final = project("advance", root)
    assert final["stop"] == "exhausted" and final["next"] == []
    assert project("advance", root) == final
    project_archives(root, tmp, second, final)
    report = next(root.glob("attempts/*/result/reports/summary.json"))
    with report.open("a") as stream:
        stream.write(" ")
    assert "changed" in project("advance", root, code=2)
    assert "changed" in project("search-archive", root, code=2)
