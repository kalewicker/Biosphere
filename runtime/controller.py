"""DIS06 operator grants and one-shot actions on verified Life cohorts."""

import hashlib
import json
from pathlib import Path

from discovery import evaluator

from . import frames
from .adapters import checked
from .plan import (
    MIB,
    compile_document,
    digest,
    encode,
    file_id,
    implementation,
    integer,
    read,
    require,
    unique,
)

OPERATIONS = ("checkpoint", "propose_continuation")
ROLES = ("discovery", "control", "sham", "validation", "random_reserve")


def arguments(sub):
    cmd = sub.add_parser("controller", help="authorize and review bounded project actions")
    cmd.add_argument("project", type=Path)
    choice = cmd.add_mutually_exclusive_group(required=True)
    choice.add_argument("--policy", type=Path)
    choice.add_argument("--decide", action="store_true")
    choice.add_argument("--approve")
    choice.add_argument("--reject")
    choice.add_argument("--revoke", action="store_true")
    choice.add_argument("--snapshot")
    cmd.add_argument("--authorize")


def revision():
    return {
        p.name: file_id(p)
        for p in map(
            Path,
            (
                __file__,
                frames.__file__,
                evaluator.__file__,
                evaluator.histograms.__file__,
                evaluator.regimes.__file__,
                evaluator.dynamics.__file__,
            ),
        )
    }


def register(s, args):
    policy = json.loads(read(args.policy), object_pairs_hook=unique)
    require(
        not s.sequence and not s.controller, "expected a project without a controller or sequence"
    )
    require(
        isinstance(policy, dict)
        and policy.keys() == {"version", "mode", "permitted", "targets", "budget"}
        and type(policy["version"]) is int
        and policy["version"] == 1,
        "invalid policy",
    )
    require(policy["mode"] in ("observe", "recommend", "act"), "unknown mode")
    allowed = policy["permitted"]
    require(
        isinstance(allowed, list)
        and len(set(allowed)) == len(allowed)
        and set(allowed) <= set(OPERATIONS),
        "invalid operations",
    )
    budget = policy["budget"]
    require(
        isinstance(budget, dict)
        and budget.keys() == {"actions", "disk_mib", "trials", "elapsed_seconds", "run_seconds"},
        "invalid budget",
    )
    for key in budget:
        integer(budget[key], 1 if key == "elapsed_seconds" else 0)
    targets = policy["targets"]
    require(isinstance(targets, dict) and 1 <= len(targets) <= 64, "expected bounded targets")
    bindings = {}
    for key, rule in targets.items():
        t = s.tasks[key]
        require(
            t["kind"] == "study"
            and t["profile"] == "life"
            and t["backend"] == "cpu"
            and t["state"] in ("queued", "held")
            and not t["attempts"],
            "register before CPU Life execution",
        )
        require(
            isinstance(rule, dict)
            and rule.keys()
            == {"roles", "locked", "calibrated", "step", "width", "target", "lag", "operation"},
            "invalid target",
        )
        require(
            type(rule["locked"]) is bool
            and type(rule["calibrated"]) is bool
            and rule["operation"] in OPERATIONS,
            "invalid action",
        )
        integer(rule["step"], 0, 4095)
        integer(rule["width"], 4, 256)
        require(rule["target"] in ("frozen", "periodic"), "unsupported detector")
        integer(rule["lag"], 2, 85)
        roles = rule["roles"]
        require(
            isinstance(roles, dict)
            and roles.keys() == {j["treatment"] for j in t["jobs"]}
            and all(r in ROLES for r in roles.values()),
            "declare every treatment role",
        )
        require(
            len(t["jobs"]) <= 64
            and (rule["step"] + 1) * len(t["jobs"]) * t["storage"]["frame_bytes_upper_bound"]
            <= 32 * MIB,
            "controller evidence limit exceeded",
        )
        bindings[key] = {"job": t["job"], "study": t["study"], "runs": t["jobs"]}
    grant = {"policy": policy, "bindings": bindings, "implementation": revision(), "head": s.tip}
    grant["id"] = digest(grant)
    if args.authorize is not None:
        require(args.authorize == grant["id"], "review the exact current grant")
        s.record("controller_grant", grant=grant)
    return {"grant": grant, "authorized": s.controller is not None}


def observations(project, t, rule):
    from biosphere import Client, ClientError

    attempt = t["attempts"][-1]
    root = project.root / "attempts" / attempt["id"] / "result"
    report = checked(root, t, attempt)
    lock = json.loads(read(root / "study.lock.json"))
    recipe = lock["recipe"]
    require(
        t["implementation"] == implementation(project.binary, t)
        and lock["study_sha256"] == t["study"]
        and encode(lock["jobs"]) == encode(t["jobs"]),
        "changed study or worker",
    )
    try:
        Client(project.binary / "biosphere").observe(root, replay=True)
    except ClientError as exc:
        raise ValueError(str(exc)) from exc
    selected = {a["run_id"]: a for a in report["attempts"] if a["selected"]}
    require(selected.keys() == {j["run_id"] for j in t["jobs"]}, "incomplete roster")
    step = rule["step"]
    checkpoints = {(c["run_id"], c["step"]): c for c in report["checkpoints"]}
    findings = {}
    pins = {}
    for run, a in sorted(selected.items()):
        samples = []
        for tick in range(step + 1):
            c = checkpoints.get((run, tick))
            require(
                c and c["attempt_id"] == a["attempt_id"],
                "complete unit-stride checkpoints required",
            )
            path = root / a["path"] / "output" / f"{tick}.life"
            raw = path.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == c["sha256"], "changed checkpoint")
            cells = frames.decode("life", raw, tick, a["seed"]).raw[28:]
            samples.append(
                {
                    "time": tick,
                    "state": hashlib.sha256(cells).hexdigest(),
                    "counts": {"live": sum(cells), "dead": len(cells) - sum(cells)},
                }
            )
        # Adjacent identical full grids certify absorption for deterministic unforced Life.
        series = {
            "run": run,
            "clock": "tick",
            "producer": "life.cpu",
            "vocabulary_version": "cells.v1",
            "types": {"live": "live", "dead": "dead"},
            "samples": samples,
            "state_scope": "full",
            "pending_changes": False,
            "autonomous": True,
            "absorbing": step > 0 and samples[-1]["state"] == samples[-2]["state"],
            "lag": rule["lag"],
        }
        result = evaluator.evaluate(
            {
                "schema": "biosphere.evaluation.v1",
                "series": series,
                "detectors": [rule["target"]],
                "width": rule["width"],
            }
        )
        findings[run] = {
            "window": result["windows"][-1],
            "digest": result["decision"]["evidence_sha256"],
        }
        manifest = path.with_suffix(".manifest.json").read_bytes()
        require(hashlib.sha256(manifest).hexdigest() == c["manifest_sha256"], "changed manifest")
        pins[run] = {"checkpoint": c, "hex": raw.hex(), "manifest": manifest.decode()}
    return findings, pins, recipe


def proposal(project, s, key):
    grant = s.controller
    policy = grant["policy"]
    rule = policy["targets"][key]
    t = s.tasks[key]
    require(grant["bindings"][key]["job"] == t["job"], "wrong campaign")
    findings, pins, recipe = observations(project, t, rule)
    operation = rule["operation"]
    protected = any(role != "discovery" for role in rule["roles"].values())
    locked = rule["locked"] or recipe["study"]["mode"] == "confirmatory"
    plan = None
    trials = 0
    run_seconds = 0
    if operation == "checkpoint":
        cost = (len(encode(pins)) + MIB - 1) // MIB
    else:
        trials = len(t["jobs"])
        execution = recipe["execution"]
        run_seconds = (
            trials * execution["budget_per_run"]["wall_seconds"] * execution.get("max_attempts", 1)
        )
        batch = "continuation-" + digest([grant["id"], key])[:32]
        doc = {
            "version": 1,
            "name": batch,
            "limits": s.limits,
            "tasks": [{"id": "restore", "kind": "restore", "source": key, "step": rule["step"]}],
        }
        plan = compile_document(project.root / "controller.json", project.binary, doc, s.tasks)
        cost = plan["reserved_mib"]
    reasons = []
    for r in findings.values():
        check = evaluator.preflight(
            {
                "target": rule["target"],
                "operation": operation,
                "permitted": policy["permitted"],
                "cost": cost,
                "remaining": policy["budget"]["disk_mib"],
                "mode": "act",
                "authorized": True,
                "locked": locked,
                "calibrated": rule["calibrated"],
                "role": "control" if protected else "discovery",
            },
            r["window"],
        )
        reasons.extend(check["reasons"])
    if plan and rule["step"] >= recipe["execution"]["stop"]["at"]:
        reasons.append("no_remaining_steps")
    item = {
        "grant": grant["id"],
        "key": key,
        "operation": operation,
        "mode": policy["mode"],
        "attempt": t["attempts"][-1]["id"],
        "evidence": t["attempts"][-1]["evidence"],
        "step": rule["step"],
        "findings": findings,
        "cost": {"actions": 1, "disk_mib": cost, "trials": trials, "run_seconds": run_seconds},
        "payload_sha256": digest(plan or pins),
        "reasons": sorted(set(reasons)),
    }
    return dict(item, id=digest(item)), plan, pins


def decide(project, s, key, approval):
    try:
        require(s.tasks[key]["state"] == "completed", "no completed source")
        item, plan, pins = proposal(project, s, key)
    except (ValueError, OSError) as error:
        # A failed verification cannot authorize an action or consume an allowance.
        if approval:
            decision = dict(s.decisions[approval], reviewed=True)
        else:
            grant = s.controller
            decision = {
                "grant": grant["id"],
                "key": key,
                "mode": grant["policy"]["mode"],
                "operation": grant["policy"]["targets"][key]["operation"],
                "reviewed": False,
                "id": digest([grant["id"], key, "unavailable"]),
            }
        decision.update(
            status="refused", reasons=["unavailable_evidence_or_plan"], diagnostic=str(error)[:512]
        )
        s.record("controller_decision", decision=decision)
        return decision
    identity = item["id"]
    if approval is not None:
        require(
            approval == identity and s.decisions[identity]["status"] == "pending",
            "stale recommendation",
        )
    reasons = list(item["reasons"])
    budget = s.controller["policy"]["budget"]
    if s.controller_expired():
        reasons.append("expired")
    if any(s.spent[k] + n > budget[k] for k, n in item["cost"].items()):
        reasons.append("budget_exhausted")
    if s.paused or s.revoked:
        reasons.append("paused_or_revoked")
    space = s.storage(project.root)
    if (
        s.reserved + item["cost"]["disk_mib"] > s.limits["disk_mib"]
        or space["protect"]
        or space["available_bytes"] < item["cost"]["disk_mib"] * MIB
    ):
        reasons.append("storage_limit")
    if plan and plan["name"] in s.batches:
        reasons.append("child_already_exists")
    if item["mode"] == "observe":
        status = "hypothetical"
    elif reasons:
        status = "refused"
    elif item["mode"] == "recommend" and approval is None:
        status = "pending"
    else:
        status = "issued"
    decision = dict(item, status=status, reasons=reasons, reviewed=approval is not None)
    s.record("controller_decision", decision=decision)
    if status == "issued":
        if plan:
            s.record("submit", plan=plan, campaign=identity)
        else:
            s.record("controller_checkpoint", identity=identity, pins=pins)
    return decision


def execute(project, args):
    require(args.policy or args.authorize is None, "authorization requires a policy")
    require((project.root / "journal.sqlite").is_file(), "missing project")
    if args.revoke:
        # Serialize with selection even when the scheduler holds its lease.
        with project.transaction() as s:
            require(s.controller, "missing controller grant")
            if not s.revoked:
                s.record("controller_revoke")
                for task in s.tasks.values():
                    if task["campaign"] in s.decisions and task["state"] in ("queued", "held"):
                        s.record("cancel", key=task["key"], reason="controller authority revoked")
            return s.status()["controller"]
    with project.lease(), project.transaction() as s:
        if args.policy:
            return register(s, args)
        require(s.controller, "missing controller grant")
        if args.snapshot is not None:
            return s.pins[args.snapshot]
        if args.reject is not None:
            d = s.decisions[args.reject]
            require(d["status"] == "pending", "expected pending recommendation")
            decision = dict(d, status="rejected", reviewed=True)
            s.record("controller_decision", decision=decision)
            return decision
        require(s.controller["implementation"] == revision(), "controller changed")
        if args.approve is not None:
            prior = s.decisions[args.approve]
            require(prior["status"] == "pending", "expected pending recommendation")
            return decide(project, s, prior["key"], args.approve)
        targets = s.controller["policy"]["targets"]
        require(
            all(
                s.tasks[key]["state"] in ("completed", "failed", "cancelled", "stopped")
                for key in targets
            ),
            "finish the entire registered cohort first",
        )
        prior = {d["key"]: d for d in s.decisions.values()}
        return [
            prior[key] if key in prior else decide(project, s, key, None) for key in sorted(targets)
        ]
