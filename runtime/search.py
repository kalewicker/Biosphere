"""Journal bounded DIS04 cohorts and read verified terminal native observations."""

import json
import statistics
import tempfile
import uuid
from pathlib import Path

from discovery import descriptors, search

from . import design, event_rng
from .adapters import checked
from .plan import compile_document, digest, encode, file_id, read, require, unique


def implementation():
    return {
        f"{path.parent.name}/{path.name}": file_id(path)
        for path in map(
            Path,
            (__file__, search.__file__, descriptors.__file__, design.__file__, event_rng.__file__),
        )
    }


def task_key(item):
    return f"cohort-{item['cohort']:04d}/point-{item['ordinal']:04d}"


def compile_batch(project, reg, recipe, proposals, previous):
    tasks = [
        {
            "id": task_key(p).split("/")[1],
            "kind": "study",
            "recipe": "source.yaml",
            "overrides": p["values"],
        }
        for p in proposals
    ]
    doc = {
        "version": 1,
        "name": task_key(proposals[0]).split("/")[0],
        "limits": reg["limits"],
        "tasks": tasks,
    }
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "source.yaml").write_text(recipe)
        plan = compile_document(root / "batch.json", project.binary, doc, search_budget=True)
    seen = {}
    for t in previous.values():
        seen.setdefault(t["study"], t["key"])
    for t, item in zip(plan["tasks"], proposals, strict=True):
        require(
            t["profile"] in ("life", "field", "hypergraph"), "expected a native grid or graph study"
        )
        require(
            t["implementation"] == plan["tasks"][0]["implementation"]
            and (
                not previous
                or t["implementation"] == next(iter(previous.values()))["implementation"]
            ),
            "search worker changed",
        )
        prior = seen.get(t["study"])
        require(
            prior is None or reg["spec"]["method"] not in ("grid", "latin"),
            "duplicate normalized design point",
        )
        t["proposal"] = {
            "candidate": item["id"],
            "ordinal": item["ordinal"],
            "method": reg["spec"]["method"],
            "duplicate_of": prior,
            "parent": item["parent"],
            "seed": reg["spec"]["seed"],
            "version": 1,
        }
        seen.setdefault(t["study"], t["key"])
    return plan


def commit(state, look, plan):
    state.record("look", decision=look)
    if plan:
        state.record("submit", plan=plan, campaign=uuid.uuid4().hex)


def register(project, path, preview):
    doc = json.loads(read(path), object_pairs_hook=unique)
    require(
        isinstance(doc, dict)
        and doc.keys() == {"schema", "recipe", "limits", "search"}
        and doc["schema"] == "biosphere.search-project.v1",
        "invalid search project",
    )
    require(isinstance(doc["recipe"], str), "expected recipe path")
    recipe = read(path.parent / doc["recipe"])
    engine = search.Search(doc["search"])
    context = {"recipe_sha256": digest(recipe), "projection": "mean_terminal.v1"}
    reg = {
        "method": "search.v1",
        "spec": doc["search"],
        "limits": doc["limits"],
        "context": context,
        "implementation": implementation(),
    }
    proposals = engine.propose(engine.width, context)
    plan = compile_batch(project, reg, recipe, proposals, {})
    profile = plan["tasks"][0]["profile"]
    available = {
        "field": {"center_u", "center_v"},
        "life": {"live_cells"},
        "hypergraph": {"live_edges"},
    }[profile]
    initial = engine.save_state()
    required = {engine.objective}
    if initial["scale"]:
        required.update(initial["scale"]["bounds"])
    require(required <= available, "unknown native endpoint")
    reg["scale"] = initial["scale"]
    look = {"next": proposals, "head": initial["sha256"], "stop": None}
    if not preview:
        with project.transaction(True) as state:
            require(not state.tip, "search requires an empty project")
            state.record("sequence", registration=reg)
            commit(state, look, plan)
    return {"registration": reg, "decision": look}


def result(project, task):
    from biosphere import Client, ClientError

    attempts = task["attempts"]
    state = task["state"]
    require(
        state in ("completed", "failed", "cancelled", "stopped"),
        "finish the current search cohort first",
    )
    receipt = {
        "id": task["proposal"]["candidate"],
        "validity": {"completed": state == "completed"},
        "outcomes": {},
        "uncertainty": {},
        "costs": {
            "attempts": len(attempts),
            "elapsed_ns": sum(a["finished"] - a["started"] for a in attempts),
        },
        "evidence": [task["job"], state],
    }
    if attempts:
        attempt = attempts[-1]
        receipt["evidence"].append(attempt["id"])
        if "evidence" in attempt:
            root = project.root / "attempts" / attempt["id"] / "result"
            checked(root, task, attempt)
            receipt["evidence"].append(attempt["evidence"])
    if state != "completed":
        return receipt
    require(attempts and "evidence" in attempts[-1], "missing completed evidence")
    try:
        report = Client(project.binary / "biosphere").observe(root, replay=True)
    except ClientError as exc:
        raise ValueError(str(exc)) from exc
    selected = [a for a in report["attempts"] if a["selected"]]
    require(
        report["study_sha256"] == task["study"]
        and selected
        and sorted(a["run_id"] for a in selected) == sorted(job["run_id"] for job in task["jobs"]),
        "incomplete search roster",
    )
    values = {}
    for a in sorted(selected, key=lambda row: row["run_id"]):
        for s in a["series"]:
            sample = s["samples"][-1]
            require(
                sample["status"] == "valid" and sample["actual_time"] == report["horizon"],
                "missing terminal sample",
            )
            values.setdefault(s["observer"], []).append(sample["value"])
    for key, xs in values.items():
        require(len(xs) == len(selected), "inconsistent series")
        receipt["outcomes"][key] = statistics.fmean(xs)
        if len(xs) > 1:
            receipt["uncertainty"][key] = statistics.stdev(xs)
    receipt["costs"]["runs"] = len(selected)
    return receipt


def advance(project, state):
    """Called under the scheduler lease. Replay prior barriers before extending the journal."""
    reg = state.sequence
    require(reg["implementation"] == implementation(), "search implementation changed")
    recipe = next(iter(state.tasks.values()))["input"]
    require(digest(recipe) == reg["context"]["recipe_sha256"], "search recipe changed")
    engine = search.Search(reg["spec"])
    proposals = engine.propose(engine.width, reg["context"])
    require(state.looks, "missing search registration")
    results, decision = [], None
    for index, look in enumerate(state.looks):
        if index:
            require(encode(results) == encode(look["results"]), "search feedback changed")
            require(encode(decision) == encode(look["decision"]), "search decision changed")
        require(
            encode(proposals) == encode(look["next"])
            and engine.save_state()["sha256"] == look["head"],
            "search replay mismatch",
        )
        if look["stop"]:
            return look
        results = []
        for item in proposals:
            task = state.tasks[task_key(item)]
            require(task["proposal"]["candidate"] == item["id"], "candidate mismatch")
            results.append(result(project, task))
        results.sort(key=lambda row: row["id"])
        decision = engine.observe(results)
        # A stop can only close the last submitted cohort. Replay all earlier
        # proposals normally, even when auditing a terminal stopped search.
        final_index = len(state.looks) - 1 - int(state.looks[-1]["stop"] == "operator")
        if state.search_stop is not None and index == final_index:
            proposals = []
        else:
            proposals = engine.propose(engine.width, reg["context"])
    require(not state.paused or state.search_stop is not None, "search project is paused")
    plan = None
    stop = "operator" if state.search_stop is not None else engine.stop
    diagnostic = None
    if proposals:
        try:
            plan = compile_batch(project, reg, recipe, proposals, state.tasks)
        except ValueError as exc:
            stop = "admission_failed"
            diagnostic = str(exc)
        if plan and state.reserved + plan["reserved_mib"] > state.limits["disk_mib"]:
            stop = "disk_budget"
            plan = None
    look = {
        "results": results,
        "decision": decision,
        "next": proposals,
        "stop": stop,
        "diagnostic": diagnostic,
        "head": engine.save_state()["sha256"],
    }
    with project.transaction() as current:
        require(current.tip == state.tip, "project changed during selection")
        commit(current, look, plan)
    return look
