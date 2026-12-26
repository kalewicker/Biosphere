"""Matched counterfactual tests for one observed Life update."""

import hashlib
import subprocess
import tempfile
from itertools import combinations
from pathlib import Path

from .plan import digest, encode, file_id, require
from .provenance import LIMIT, load, sliced

MAX_TESTS = 128


def design(data, args, worker):
    require(data["engine"] == "life", "attribution requires a CPU Life trace")
    model = data["origin"]["model"]
    p = model["parameters"]
    size = p["height"] * p["width"]
    require(args.object or not args.endpoint, "--endpoint requires --object")
    require(
        not args.members_only or (args.object and args.endpoint != "presence"),
        "--members-only requires a tracked object endpoint",
    )
    ancestry = sliced(data, args.event, "backward")
    events = data["events"]
    target = events[ancestry["event"]]
    end, op, site = target["key"]
    start = args.at
    require(op == "life" and 0 <= start < end, "choose an update after the intervention tick")
    require(0 < size * (end - start + 1) <= LIMIT and end <= 256, "invalid replay window")

    # Reconstruct every source frame, including any journal write already committed at the cut.
    frames = [[-1] * size for _ in range(end - start + 1)]
    producers = {}
    versions = {}
    for i, event in enumerate(events):
        t, kind, j = event["key"]
        if not start <= t <= end:
            continue
        write = event["writes"][0]
        require(0 <= j < size and j == write["site"] and write["value"] in (0, 1), "invalid cell")
        if kind == "set_cell":
            require(t == start and j in producers, "cannot replay across a later journal edit")
        else:
            require(frames[t - start][j] == -1, "duplicate grid update")
        frames[t - start][j] = write["value"]
        versions[t, j] = i
        if t == start:
            producers[j] = i
    require(all(-1 not in frame for frame in frames), "incomplete source trajectory")
    outcome = {"event": target["id"], "tick": end, "site": site, "value": frames[-1][site]}
    if args.object:
        from .object_attribution import select

        require(outcome["value"] == 1, "choose a live cell in the target object")
        details, members = select(
            p, frames, start, site, args.object, args.endpoint or "persistence", events, versions
        )
        outcome.update(details)
    else:
        members = set(ancestry["indices"])
    eligible = sorted(j for j, i in producers.items() if i in members)
    initial_members = None
    if args.object and outcome["endpoint"] != "presence":
        initial_members = set(outcome["reference"][0]["sites"])
    if args.members_only:
        sites = sorted(initial_members)
    elif args.sites is not None:
        sites = sorted(set(args.sites))
        require(
            len(sites) == len(args.sites) and set(sites) <= set(eligible),
            "sites must be distinct producers in the backward slice",
        )
    else:
        sites = [j for j in eligible if not args.live_only or frames[0][j]]
    n = len(sites)
    tests = n + (n * (n - 1) // 2 if args.pairs else 0)
    require(n > 0, "no eligible intervention sites")
    require(not args.pairs or n >= 2, "pairs require at least two sites")
    require(tests <= MAX_TESTS, f"{tests} tests exceed the {MAX_TESTS} test limit, narrow --sites")
    candidates = []
    for j in sites:
        event = events[producers[j]]
        candidates.append(
            {
                "site": j,
                "x": j % p["width"],
                "y": j // p["width"],
                "value": frames[0][j],
                "event": event["id"],
                "entity": event["writes"][0].get("entity"),
            }
        )
        if initial_members is not None:
            candidates[-1]["member_at_edit"] = j in initial_members
    plan = {
        "format": "biosphere.object-attribution.v1" if args.object else "biosphere.attribution.v1",
        "trace": data["sha256"],
        "worker": file_id(worker),
        "target": outcome,
        "at": start,
        "eligible_sites": eligible,
        "candidates": candidates,
        "pairs": args.pairs,
        "tests": tests,
        "arms": 1 + 2 * tests,
        "operation": "flip_binary",
    }
    return plan, frames


def replay(worker, request, model, frames, edits):
    request.write_text(
        encode({"model": model, "cells": frames[0], "steps": len(frames) - 1, "edits": edits})
    )
    proc = subprocess.run(
        [worker, "--counterfactual", request], check=False, capture_output=True, timeout=15
    )
    require(proc.returncode == 0, "counterfactual worker failed " + proc.stderr.decode()[:400])
    trajectory = proc.stdout
    initial = bytearray(frames[0])
    for edit in edits:
        initial[edit["site"]] = edit["new"]
    require(
        len(trajectory) == len(initial) * len(frames)
        and trajectory.startswith(initial)
        and max(trajectory) <= 1,
        "invalid counterfactual trajectory",
    )
    return trajectory


def measure(plan, control, changed, size, observe):
    target = plan["target"]
    extra = {}
    if observe:
        series, extra = observe(changed)
        ticks = [t for t, v in series if not v]
        value = series[-1][1]
    else:
        site = target["site"]
        ticks = [
            plan["at"] + i
            for i, (a, b) in enumerate(zip(control[site::size], changed[site::size]))
            if a != b
        ]
        value = changed[len(changed) - size + site]
    distances = [
        sum(
            a != b for a, b in zip(control[offset : offset + size], changed[offset : offset + size])
        )
        for offset in range(0, len(control), size)
    ]
    return {
        **extra,
        "value": value,
        "delta": value - target["value"],
        "different_ticks": ticks,
        "status": "changed" if value != target["value"] else "recovered" if ticks else "unchanged",
        "grid_hamming": distances,
        "trajectory_sha256": hashlib.sha256(changed).hexdigest(),
    }


def experiment(plan, frames, arm):
    control = arm([])
    require(control == b"".join(map(bytes, frames)), "control diverged from trace")
    observe = None
    control_series = None
    if "object" in plan.get("target", {}):
        from .object_attribution import observer

        observe = observer(plan, frames[0])
        series, _ = observe(control)
        control_series = [v for _, v in series]
        require(all(control_series), "object control diverged from reference")
    sites = [c["site"] for c in plan["candidates"]]
    singles = {}
    results = []
    minimal = []
    for order in (1, 2) if plan["pairs"] else (1,):
        for group in combinations(sites, order):
            sham = [{"site": j, "old": frames[0][j], "new": frames[0][j]} for j in group]
            require(arm(sham) == control, "sham diverged from control")
            edits = [dict(e, new=1 - e["old"]) for e in sham]
            result = measure(plan, control, arm(edits), len(frames[0]), observe)
            result.update(edits=edits, sham_matched=True)
            if order == 1:
                singles[group[0]] = result["delta"]
            else:
                result["interaction"] = result["delta"] - sum(singles[j] for j in group)
            if result["delta"] and (order == 1 or not any(singles[j] for j in group)):
                minimal.append(list(group))
            results.append(result)
    return {
        "control_sha256": hashlib.sha256(control).hexdigest(),
        "control_series": control_series
        if control_series is not None
        else list(control[plan["target"]["site"] :: len(frames[0])]),
        "minimal_flips": minimal,
        "counts": {
            k: sum(r["status"] == k for r in results) for k in ("changed", "recovered", "unchanged")
        },
        "results": results,
    }


def execute(args):
    if args.export:
        require(not args.export.exists(), "attribution export already exists")
    data = load(args.trace)
    worker = args.bin / "biosphere-life"
    plan, frames = design(data, args, worker)
    report = {"plan": plan, "plan_sha256": digest(plan), "preview": args.preview}
    require(
        args.expect_plan is None or args.expect_plan == report["plan_sha256"],
        "attribution plan digest mismatch",
    )
    if not args.preview:
        with tempfile.TemporaryDirectory() as tmp:

            def arm(edits):
                return replay(
                    worker, Path(tmp) / "arm.json", data["origin"]["model"], frames, edits
                )

            report.update(experiment(plan, frames, arm))
    report["sha256"] = digest(report)
    if args.export:
        with args.export.open("x") as f:
            f.write(encode(report) + "\n")
        return {k: v for k, v in report.items() if k != "results"}
    return report
