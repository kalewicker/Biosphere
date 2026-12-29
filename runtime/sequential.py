"""Registered pilot expansion with fixed or information-based batch selection."""

import json
import uuid
from collections import Counter
from itertools import product
from pathlib import Path

from . import allocation as adaptive
from . import calibration, factorial, power, robust
from .plan import compile_document, digest, integer, read, require, unique


def load(path):
    return json.loads(read(path), object_pairs_hook=unique)


def counts(task):
    d = calibration.design(task)
    if "founders" in d:
        return {"paired": len(d["founders"])}
    return dict(
        Counter(
            factorial.stratum(c, d["moderator"])
            for cohort in d["cohorts"].values()
            for c in cohort.values()
        )
    )


def eligible_sizes(inputs):
    """Retain resource-feasible sizes that could reject with ideal contrasts."""
    _, doc, spec, task = inputs
    choices = power.allocations(calibration.design(task), spec["term"])
    sizes = set()
    for pairs in product(*choices.values()):
        if not all(power.can_reject(lo, hi, spec["term"]) for lo, hi in pairs):
            continue
        cost = power.cost(
            task, doc["tasks"][0], doc["limits"], dict(zip(choices, pairs)), spec["max_ticks"]
        )
        if not cost["blocked"]:
            sizes.add(tuple(map(sum, zip(*pairs))))
    for scenario in spec["scenarios"].values():
        signs = {
            power.model(scenario, *pairs[-1], spec["term"])[0] > 0 for pairs in choices.values()
        }
        require(len(signs) == 1, "inconsistent target direction across cohorts")
    return sorted(sizes)


def compile_sequence(binary, path):
    cfg = load(path)
    require(
        isinstance(cfg, dict)
        and set(cfg) - {"allocation"}
        == {"pilot", "additional_designs", "max_pilot_ticks", "target", "assumptions"},
        "invalid sequence configuration",
    )
    menu = "allocation" in cfg
    cap = integer(cfg["max_pilot_ticks"])
    extra = cfg["additional_designs"]
    require(
        isinstance(extra, list) and 1 <= len(extra) <= 15,
        "expected one to fifteen additional designs",
    )
    inputs = power.prepare(
        binary, path.parent / cfg["target"], path.parent / cfg["assumptions"], True
    )
    _, target, spec, task = inputs
    require(
        "stress_probability" in spec and "forecast" not in target["tasks"][0],
        "sequence requires robust assumptions and fresh target",
    )
    base = (path.parent / cfg["pilot"]).resolve()
    doc = load(base)
    require(
        isinstance(doc, dict)
        and isinstance(doc["tasks"], list)
        and len(doc["tasks"]) == 1
        and doc["tasks"][0]["kind"] == task["kind"]
        and "forecast" not in doc["tasks"][0],
        "expected one fresh pilot task",
    )
    plans = []
    batches = []
    seen = calibration.founders(task)
    ticks = disk = 0
    for i, design in enumerate(
        [base.parent / doc["tasks"][0]["plan"]] + [path.parent / p for p in extra], 1
    ):
        item = dict(doc["tasks"][0], plan=str(design))
        plan = compile_document(base, binary, dict(doc, name=f"pilot{i:02}", tasks=[item]))
        t = plan["tasks"][0]
        require(
            t["kind"] == task["kind"] and calibration.protocol(t) == calibration.protocol(task),
            "pilot protocol mismatch",
        )
        ids = calibration.founders(t)
        require(
            not ids.keys() & seen.keys() and set(seen.values()).isdisjoint(ids.values()),
            "overlapping sequence founders",
        )
        seen.update(ids)
        size = counts(t)
        allocation = (
            {"paired": (size["paired"], 0)}
            if "paired" in size
            else {"total": (size["low"], size["high"])}
        )
        cost = power.cost(t, item, plan["limits"], allocation, cap)
        ticks += cost["ticks"]
        disk += plan["reserved_mib"]
        require(menu or ticks <= cap, "pilot tick budget exceeded")
        require(
            (menu or disk <= plan["limits"]["disk_mib"])
            and not (set(cost["blocked"]) - ({"max_ticks"} if menu else set())),
            "pilot resource budget exceeded",
        )
        batches.append(
            {
                "task": t["key"],
                "counts": size,
                "ticks": cost["ticks"],
                "runs": cost["runs"],
                "plan_sha256": digest(plan),
            }
        )
        if menu:
            d = calibration.design(t)
            discovery = (
                size
                if "paired" in size
                else dict(
                    Counter(
                        factorial.stratum(c, d["moderator"])
                        for c in d["cohorts"]["discovery"].values()
                    )
                )
            )
            batches[-1].update(disk_mib=plan["reserved_mib"], discovery=discovery)
        plans.append(plan)
    registration = {
        "method": "sequence.v1",
        "config": str(path),
        "limits": doc["limits"],
        "batches": batches,
        "max_pilot_ticks": cap,
        "planned_ticks": ticks,
        "disk_mib": disk,
        "target_power": spec["target_power"],
        "assumptions": spec,
        "target_study": task["study"],
        "inputs_sha256": digest([cfg, target, spec, task]),
        "eligible_sizes": eligible_sizes(inputs),
    }
    if menu:
        adaptive.register(registration, cfg["allocation"])
        registration["menu_ticks"] = registration.pop("planned_ticks")
        registration["menu_disk_mib"] = registration.pop("disk_mib")
    return registration, plans, inputs


def outlook(reg, index, losses):
    """Upper ceiling on admission, assuming all remaining blocks and tests succeed."""
    batches = reg["batches"]
    totals = Counter()
    rows = []
    for i, batch in enumerate(batches, 1):
        totals.update(batch["counts"])
        if i <= index:
            continue
        alpha = 0.025 / len(batches) / len(totals)
        rates = {
            k: robust.completion_floor(n - losses.get(k, 0), n, alpha) for k, n in totals.items()
        }
        low = rates.get("paired", rates.get("low"))
        ceiling = max(
            (low**lo * rates.get("high", 1) ** hi for lo, hi in reg["eligible_sizes"]), default=0
        )
        rows.append(
            {
                "look": i,
                "additional_founders": sum(sum(b["counts"].values()) for b in batches[index:i]),
                "additional_ticks": sum(b["ticks"] for b in batches[index:i]),
                "ceiling": ceiling,
            }
        )
    return rows


def decide(reg, index, losses, success=False):
    future = outlook(reg, index, losses)
    possible = next((r for r in future if r["ceiling"] + 1e-14 >= reg["target_power"]), None)
    if success:
        status = "success"
    elif not future:
        status = "unresolved"
    elif possible is None:
        status = "futility"
    else:
        status = "continue"
    return {
        "look": index,
        "decision": status,
        "charged_ticks": sum(b["ticks"] for b in reg["batches"][:index]),
        "losses": losses,
        "remaining": future,
        "earliest_possible": possible if status == "continue" else None,
        "next_task": reg["batches"][index]["task"] if status == "continue" else None,
    }


def record(state, decision, plans):
    state.record("look", decision=decision)
    if decision["next_task"]:
        plan = next(p for p in plans if p["tasks"][0]["key"] == decision["next_task"])
        state.record("submit", plan=plan, campaign=uuid.uuid4().hex)


def register(project, path):
    reg, plans, _ = compile_sequence(project.binary, path.resolve())
    decision = adaptive.decide(reg, [], {}) if "allocation" in reg else decide(reg, 0, {})
    with project.transaction(True) as state:
        require(not state.tip, "sequence requires an empty project")
        state.record("sequence", registration=reg)
        record(state, decision, plans)
    return {"registration": reg, "decision": decision}


def advance(project, export=None):
    require(export is None or not export.exists(), "choose a new export directory")
    require((project.root / "journal.sqlite").is_file(), "project does not exist")
    with project.lease():
        with project.transaction() as state:
            require(state.sequence, "not a sequential project")
            if state.sequence["method"] == "search.v1":
                require(export is None, "search feedback is recorded in the project journal")
            else:
                require(
                    all(t["state"] in ("completed", "failed") for t in state.tasks.values()),
                    "finish the registered pilot batch first",
                )
            keys = list(state.tasks)
        if state.sequence["method"] == "search.v1":
            from . import search

            return search.advance(project, state)
        if state.sequence["method"] == "portfolio.v1":
            from . import portfolio

            require(export is None, "exploratory portfolios have no held-out export")
            return portfolio.advance(project, state, keys)
        reg, plans, inputs = compile_sequence(project.binary, Path(state.sequence["config"]))
        require(digest(reg) == digest(state.sequence), "registered sequence inputs changed")
        if not keys:
            return state.looks[-1]
        index = len(keys)
        roster = {}
        pilot = calibration.fit(project, keys, roster)
        losses = {k: len(v["planned"]) - len(v["valid"]) for k, v in roster.items()}
        context = {
            "registration_sha256": digest(reg),
            "look": index,
            "max_looks": len(plans),
            "tasks": keys,
        }
        if "allocation" in reg:
            context.update(
                max_looks=reg["max_looks"],
                review_bound=reg["review_bound"],
                allocation=reg["allocation"],
            )
        result = None
        reason = None
        if any(s["valid"] < 2 for s in pilot["strata"].values()):
            reason = "insufficient valid founders"
        else:
            try:
                result, files = power.evaluate(project.binary, inputs, pilot, roster, context)
            except calibration.UndefinedDirection as error:
                reason = str(error)
        success = result is not None and result["recommended"] is not None
        decision = (
            adaptive.decide(reg, keys, losses, pilot, success)
            if "allocation" in reg
            else decide(reg, index, losses, success)
        )
        decision.update(
            pilot_sha256=digest(pilot),
            reason=reason,
            valid={k: s["valid"] for k, s in pilot["strata"].items()},
            states=pilot["states"],
            report_sha256=digest(result) if result else None,
            best_lower=max(
                (r["worst_lower"] for r in result["candidates"] if not r["cost"]["blocked"]),
                default=None,
            )
            if result
            else None,
        )
        with project.transaction() as current:
            require(current.tip == state.tip, "project changed during review")
            if current.looks[-1]["look"] == index:
                require(
                    digest(current.looks[-1]) == digest(decision), "sequential decision changed"
                )
            else:
                record(current, decision, plans)
        if export is not None and result:
            power.write_export(export, result, files)
        return decision
