"""Run, resume or independently replay the preregistered CPU selection fixture."""

import argparse
import json
import sqlite3
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from . import templates
from .archive import digest, open_archive
from .model import CFG, FORK, SIDE, STOP, masks, observe, propose, selections


def evaluate(worker, rule, initial, steps):
    try:
        proc = subprocess.run(
            [worker, *map(str, masks(rule)), str(steps)],
            check=False,
            input=initial,
            capture_output=True,
            timeout=CFG["worker_timeout_seconds"],
        )
    except subprocess.TimeoutExpired:
        return {"reason": "timeout"}
    except OSError as exc:
        return {"reason": f"launch errno {exc.errno}"}
    if proc.returncode:
        return {"reason": f"exit {proc.returncode}", "stderr": proc.stderr[:512].hex()}
    return {"data": proc.stdout.hex()}


def trial(log, worker, role, rule, seed, initial, parent=None, design=None):
    start = FORK if parent else 0
    steps = (CFG["short_stop"] if role == "discovery" else STOP) - start
    task = {
        "id": f"{role}-{rule}-{seed}",
        "role": role,
        "rule": rule,
        "seed": seed,
        "masks": list(masks(rule)),
        "start": start,
        "steps": steps,
    }
    if parent:
        task["parent"] = parent["id"]
        if parent["status"] != "complete":
            result = dict(task, status="blocked", reason="failed parent")
            log.record("blocked", result)
            return result, None
        initial = bytes.fromhex(parent["data"])[FORK * 256 : (FORK + 1) * 256]
        task["checkpoint"] = sha256(initial).hexdigest()
        if role == "perturbation" and design and design["intervention"] == "shuffle":
            initial, task["edit"] = templates.shuffle(initial, seed, design["master_seed"])
        elif role == "perturbation":
            x, y = CFG["flip_xy"]
            cells = bytearray(initial)
            i = y * SIDE + x
            cells[i] ^= 1
            task["edit"] = {"x": x, "y": y, "before": initial[i], "after": cells[i]}
            initial = bytes(cells)
    task["initial"] = sha256(initial).hexdigest()
    fresh = log.peek() is None
    log.record("start", task)
    if fresh:
        raw = evaluate(worker, rule, initial, steps)
    elif (saved := log.peek()) is None:
        raw = {"reason": "interrupted after start"}
    else:
        raw = {k: saved[k] for k in ("data", "reason", "stderr") if k in saved}
    history = None
    if "data" in raw:
        data = bytes.fromhex(raw["data"])
        try:
            if len(data) != (steps + 1) * 256 or not data.startswith(initial):
                raise ValueError("invalid frame count or initial state")
            frames = [data[i : i + 256] for i in range(0, len(data), 256)]
            metrics, history = observe(rule, frames, parent["history"] if parent else None)
            if role == "control" and data != bytes.fromhex(parent["data"])[FORK * 256 :]:
                raise ValueError("control suffix mismatch")
            result = dict(task, status="complete", data=raw["data"], metrics=metrics)
        except ValueError as exc:
            result = dict(task, status="failed", data=raw["data"], reason=str(exc))
    else:
        if not raw.get("reason"):
            raise ValueError("missing worker result")
        result = dict(task, status="failed", **raw)
    log.record("result", result)
    return result, history


def totals(rows):
    good = [r["metrics"] for r in rows if r["status"] == "complete"]
    return {
        "available": len(good),
        "missing": len(rows) - len(good),
        "survived": sum(m["survived"] for m in good) if good else None,
        "retained": sum(len(m["retained"]) for m in good) if good else None,
        "pending": sum(len(m["pending"]) for m in good) if good else None,
    }


def summarize(groups):
    pairs = [
        (c["metrics"], p["metrics"])
        for _, c, p in groups
        if c["status"] == p["status"] == "complete"
    ]
    return {
        "parent": totals([a for a, _, _ in groups]),
        "control": totals([c for _, c, _ in groups]),
        "perturbation": totals([p for _, _, p in groups]),
        "paired": {
            "available": len(pairs),
            "missing": len(groups) - len(pairs),
            "survival_delta": sum(p["survived"] - c["survived"] for c, p in pairs)
            if pairs
            else None,
            "retained_delta": sum(len(p["retained"]) - len(c["retained"]) for c, p in pairs)
            if pairs
            else None,
        },
    }


def campaign(log, worker, on_pick=None, design=None):
    plan = propose() if design is None else templates.plan(design)
    cfg = plan["settings"]
    binary = log.peek()["worker"] if log.readonly else sha256(worker.read_bytes()).hexdigest()
    log.record("plan", dict(plan, worker=binary))
    trials, scores, groups, picks = [], {}, {}, []
    for proposal in plan["proposals"]:
        rule = proposal["item"]
        block = []
        for seed in cfg["discovery_seeds"]:
            result, _ = trial(
                log, worker, "discovery", rule, seed, bytes.fromhex(plan["starts"][str(seed)])
            )
            trials.append(result)
            block.append(result)
        scores[rule] = (
            sum(sum(r["metrics"]["scores"]) for r in block)
            if all(r["status"] == "complete" for r in block)
            else None
        )

    eligible = None not in scores.values()
    ranking = sorted(scores, key=scores.get, reverse=True) if eligible else []
    if eligible:
        choices = selections(scores) if design is None else templates.promote(scores, design)
        for pick in choices:
            log.record("pick", pick)
            picks.append(pick)
            if on_pick:
                on_pick(len(picks))
    policies = {p["rule"]: p["policy"] for p in picks}
    exclusion = "outside top eight and undrawn" if eligible else "incomplete discovery"
    if design and eligible:
        exclusion = "unselected" if picks else "exploration only"
    membership = [
        {
            "rule": r,
            "score": s,
            "rank": ranking.index(r) + 1 if eligible else None,
            "decision": policies.get(r, exclusion),
        }
        for r, s in scores.items()
    ]
    policy = {"proposals": plan["proposals"], "membership": membership, "picks": picks}
    log.record("policy", policy)
    for rule in policies:
        groups[rule] = []
        for seed in cfg["validation_seeds"]:
            parent, history = trial(
                log, worker, "parent", rule, seed, bytes.fromhex(plan["starts"][str(seed)])
            )
            children = [
                trial(log, worker, role, rule, seed, None, dict(parent, history=history), design)[0]
                for role in ("control", "perturbation")
            ]
            group = [parent, *children]
            groups[rule].append(group)
            trials.extend(group)
    counts = Counter(r["status"] for r in trials)
    counts["unstarted"] = cfg["max_trials"] - len(trials)
    report = {
        "protocol": cfg["protocol"],
        "worker": binary,
        "budget": plan["budget"],
        "counts": {k: counts[k] for k in ("complete", "failed", "blocked", "unstarted")},
        "unstarted_reason": None if eligible else exclusion,
        "completed_updates": sum(r["steps"] for r in trials if r["status"] == "complete"),
        "exceptions": [
            {k: r[k] for k in ("id", "status", "reason")}
            for r in trials
            if r["status"] != "complete"
        ],
        "policy_sha256": digest(policy),
        "picks": picks,
        "by_rule": {str(r): summarize(g) for r, g in groups.items()},
        "by_policy": {
            p: summarize([g for r in groups if policies[r] == p for g in groups[r]])
            for p in sorted(set(policies.values()))
        },
    }
    log.record("report", report)
    if log.length != log.position:
        raise ValueError("trailing events")
    return policy, dict(report, archive_sha256=log.chain)


def run(root, mode, worker=None, on_pick=None, design=None):
    with open_archive(root, mode) as log:
        policy, report = campaign(log, worker, on_pick, design)
        for name, obj in (("policy", policy), ("report", report)):
            path = root / (name + ".json")
            data = json.dumps(obj, indent=2, sort_keys=True) + "\n"
            if mode == "verify" or path.exists():
                if path.read_text() != data:
                    raise ValueError(f"invalid {name} export")
            else:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(data)
                tmp.replace(path)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    for mode in ("run", "resume", "verify"):
        command = commands.add_parser(mode)
        command.add_argument("root", type=Path)
        command.add_argument("--design", type=Path)
        if mode != "verify":
            command.add_argument("--bin", type=Path, default=Path("build/cpu-dev"))
    args = parser.parse_args()
    if args.command == "plan":
        print(json.dumps(propose(), indent=2))
        return
    worker = None if args.command == "verify" else args.bin / "biosphere-rules"
    try:
        design = json.loads(args.design.read_text()) if args.design else None
        report = run(args.root, args.command, worker, design=design)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps({k: report[k] for k in ("counts", "by_policy", "archive_sha256")}, indent=2))
    return int(report["counts"]["complete"] != report["budget"]["trials"])


if __name__ == "__main__":
    raise SystemExit(main())
