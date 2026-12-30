"""DIS08. Owner-frozen native work menus and project-scoped requests."""

import json
import secrets
import sys
import time

from . import lifecycle
from .adapters import checked
from .plan import (
    compile_plan,
    digest,
    implementation,
    integer,
    name,
    read,
    require,
    unique,
)

OPERATIONS = {
    "list",
    "propose",
    "estimate",
    "validate",
    "submit",
    "execute",
    "pause",
    "resume",
    "inspect",
    "export",
    "branch",
    "continue",
}
CHILDREN = {"fork": "branch", "restore": "continue"}


def arguments(sub):
    grant = sub.add_parser("grant", help="issue a one-submission research capability")
    grant.add_argument("project")
    grant.add_argument("policy")
    revoke = sub.add_parser("revoke", help="withdraw a research grant")
    revoke.add_argument("project")
    revoke.add_argument("grant")
    request = sub.add_parser("research", help="read one scoped JSON request from stdin")
    request.add_argument("project")


def issue(project, path):
    """Trusted operator side. Only the operator supplies files."""
    policy = json.loads(read(path), object_pairs_hook=unique)
    require(
        isinstance(policy, dict)
        and policy.keys()
        == {
            "schema",
            "manifest",
            "operations",
            "ttl_seconds",
            "max_trials",
            "max_disk_mib",
            "interest",
        }
        and policy["schema"] == "biosphere.grant.v1",
        "invalid research grant",
    )
    ops = policy["operations"]
    require(
        isinstance(ops, list) and ops and len(ops) == len(set(ops)) and set(ops) <= OPERATIONS,
        "unsupported permission",
    )
    ttl = integer(policy["ttl_seconds"], 1, 86400)
    integer(policy["max_trials"])
    integer(policy["max_disk_mib"])
    plan = compile_plan(path.parent / policy["manifest"], project.binary)
    require(len(plan["tasks"]) <= 128, "menu exceeds 128 entries")
    interest = policy["interest"]
    if interest is not None:
        require(
            isinstance(interest, dict)
            and interest.keys() == {"treatment", "comparison", "minimum_gain", "count"}
            and name(interest["treatment"]) != name(interest["comparison"]),
            "invalid paired interest definition",
        )
        integer(interest["count"], 1, 128)
        integer(interest["minimum_gain"])
    for t in plan["tasks"]:
        require(
            t["kind"] in ("study", "fork", "restore")
            and t["profile"] in ("life", "field", "hypergraph")
            and t["backend"] == "cpu"
            and "plugin" not in t
            and "storage" in t
            and t["max_attempts"] == 1,
            "expected native CPU work with one project attempt",
        )
        if t["kind"] == "study" and interest:
            pairs = {(j["treatment"], j["seed"]) for j in t["jobs"]}
            require(
                len(pairs) == len(t["jobs"]) == 2 * len({j["seed"] for j in t["jobs"]})
                and t["profile"] == "life"
                and {j["treatment"] for j in t["jobs"]}
                == {interest["treatment"], interest["comparison"]},
                "expected paired Life treatments",
            )
    token = secrets.token_urlsafe(32)
    key = digest(token)
    with project.transaction(allow_empty=True) as s:
        meta = lifecycle.read(s.db)
        require(
            meta and not meta["archived"] and not s.sequence and not s.controller,
            "expected active ordinary project",
        )
        require(
            (not s.limits or s.limits == plan["limits"]) and plan["name"] not in s.batches,
            "project limits or batch conflict",
        )
        now = time.time_ns()
        grant = {
            "id": key,
            "project": meta["id"],
            "issued_ns": now,
            "expires_ns": now + ttl * 10**9,
            "operations": sorted(ops),
            "max_trials": policy["max_trials"],
            "max_disk_mib": policy["max_disk_mib"],
            "interest": interest,
            "menu": digest(plan),
        }
        s.record("research_grant", grant=grant, plan=plan)
    return {"token": token, "grant": grant}


def revoke(project, key):
    with project.transaction(allow_empty=True) as s:
        require(key in s.grants, "unknown grant")
        if not s.grants[key]["revoked"]:
            s.record("research_revoke", grant_id=key)
            for task in s.tasks.values():
                if task["campaign"] == key and task["state"] in ("held", "queued"):
                    s.record("cancel", key=task["key"], reason="research grant revoked")
    return {"revoked": key}


def authorize(s, token, operation):
    require(isinstance(token, str) and len(token) == 43, "invalid capability")
    scope = s.grants.get(digest(token))
    require(scope and not scope["revoked"], "invalid or revoked capability")
    grant = scope["grant"]
    meta = lifecycle.read(s.db)
    require(
        meta and meta["id"] == grant["project"] and not meta["archived"],
        "inactive or different project",
    )
    require(grant["issued_ns"] <= time.time_ns() < grant["expires_ns"], "capability expired")
    require(operation in grant["operations"], "operation denied")
    return scope


def entry(t):
    return {
        "key": t["key"],
        "kind": t["kind"],
        "profile": t["profile"],
        "experiment": t["experiment"],
        "source": t.get("source"),
        "after": t["after"],
        "overrides": t.get("overrides", {}),
        "trials": t["storage"]["runs"],
        "disk_mib": t["disk_mib"],
        "host_mib": t["host_mib"],
    }


def draft(scope, keys):
    grant = scope["grant"]
    menu = scope["plan"]
    require(
        isinstance(keys, list) and keys and len(keys) == len(set(keys)), "select distinct tasks"
    )
    wanted = set(keys)
    tasks = [t for t in menu["tasks"] if t["key"] in wanted]
    require(len(tasks) == len(keys), "unknown selection")
    for t in tasks:
        require(
            set(t["after"]) <= wanted and ("source" not in t or t["source"] in wanted),
            "include all dependencies",
        )
        if t["kind"] in CHILDREN:
            require(CHILDREN[t["kind"]] in grant["operations"], "child operation denied")
    entries = [entry(t) for t in tasks]
    trials = sum(t["trials"] for t in entries)
    disk = sum(t["disk_mib"] for t in entries)
    require(
        trials <= grant["max_trials"] and disk <= grant["max_disk_mib"], "selection exceeds grant"
    )
    interest = grant["interest"]
    review = {
        "grant": grant["id"],
        "tasks": entries,
        "estimated_trials": trials,
        "reserved_mib": disk,
        "limits": menu["limits"],
        "interest": interest,
        "archive": "retain all trials including failures",
        "output": "biosphere.research-report.v1",
        "unknown": ["completion", "observed outcomes", "number qualifying"],
    }
    if interest:
        review["criterion"] = "minimum paired gain in terminal live cells across every planned seed"
    return dict(review, id=digest(review)), dict(
        menu,
        tasks=tasks,
        reserved_mib=disk,
        budget_warning=disk * 100
        >= menu["limits"]["disk_mib"] * menu["limits"].get("warn_percent", 70),
    )


def admit(project, s, scope, op, request):
    review, plan = draft(scope, request["tasks"])
    if op in ("propose", "estimate"):
        return review
    require(request["id"] == review["id"], "draft changed")
    if scope.get("submission"):
        require(scope["submission"] == review, "grant already consumed")
        return review
    require(
        not s.sequence
        and not s.controller
        and not s.paused
        and plan["limits"] == s.limits
        and plan["name"] not in s.batches,
        "project no longer admits this draft",
    )
    require(
        s.reserved + plan["reserved_mib"] <= s.limits["disk_mib"], "project disk budget exhausted"
    )
    for t in plan["tasks"]:
        require(implementation(project.binary, t) == t["implementation"], "implementation changed")
    if op == "submit":
        key = scope["grant"]["id"]
        authorize(s, request["token"], op)
        s.record("research_submission", grant_id=key, review=review)
        s.record("submit", plan=plan, campaign=key)
    return review


def evidence(project, t):
    result = dict(entry(t), state=t["state"], attempts=[])
    if t["state"] == "blocked":
        result["waiting_for"] = t["waiting_for"]
        result["blocked_arms"] = t.get("blocked_arms", [])

    for a in t["attempts"]:
        row = {
            k: a[k]
            for k in ("id", "state", "started", "finished", "evidence", "report_sha256")
            if k in a
        }
        if "evidence" in a:
            report = checked(project.root / "attempts" / a["id"] / "result", t, a)
            row["runs"] = [
                {k: r[k] for k in ("run_id", "seed", "treatment", "state", "value") if k in r}
                for r in report["runs"]
            ]
            row["checkpoints"] = report.get("checkpoints", [])
        result["attempts"].append(row)
    return result


def report(project, scope, tasks):
    review = scope["submission"]
    rows = [evidence(project, t) for t in tasks]
    interest = review["interest"]
    qualified = []
    if interest:
        require(
            all(
                t["state"] in ("completed", "failed", "cancelled", "stopped", "blocked")
                for t in tasks
            ),
            "incomplete cohort",
        )
        for t, row in zip(tasks, rows, strict=True):
            if t["state"] != "completed" or t["kind"] != "study":
                continue
            runs = row["attempts"][-1]["runs"]
            roster = {(j["run_id"], j["treatment"], j["seed"]) for j in t["jobs"]}
            require(
                len(runs) == len(roster)
                and all(r["state"] == "completed" for r in runs)
                and {(r["run_id"], r["treatment"], r["seed"]) for r in runs} == roster,
                "incomplete comparison",
            )
            values = {(r["treatment"], r["seed"]): r["value"] for r in runs}
            gain = min(
                values[interest["treatment"], seed] - values[interest["comparison"], seed]
                for seed in {r["seed"] for r in runs}
            )
            row["minimum_gain"] = gain
            if gain >= interest["minimum_gain"]:
                qualified.append({"key": t["key"], "minimum_gain": gain})
        qualified.sort(key=lambda r: (-r["minimum_gain"], r["key"]))
        qualified = qualified[: interest["count"]]
    data = {"schema": review["output"], "draft": review, "evidence": rows, "qualified": qualified}
    return dict(data, sha256=digest(data))


def execute(project, token):
    """Recover or start only this grant's tasks. Recheck authority between launches."""
    with project.lease() as lease:
        while True:
            with project.transaction() as s:
                scope = authorize(s, token, "execute")
                require(scope.get("submission"), "submit first")
                key = scope["grant"]["id"]
                states = {k: t["state"] for k, t in s.task_rows(key).items()}
                if scope["paused"] or s.paused:
                    return {"paused": True, "tasks": states}
                running = [t for t in s.tasks.values() if t["state"] == "running"]
                if running:
                    require(
                        len(running) == 1 and running[0]["campaign"] == key,
                        "owner recovery required",
                    )
                    task = running[0]
                    s.record("recover", key=task["key"])
                else:
                    task = s.select(project.root, grant_id=key)
                    if not task:
                        return {"paused": False, "tasks": states}
                authorize(s, token, "execute")
            project.dispatch(task, lease, bool(running))


def request(project, doc):
    require(
        isinstance(doc, dict) and isinstance(doc.get("operation"), str), "invalid research request"
    )
    op = doc["operation"]
    fields = {
        "propose": {"tasks"},
        "estimate": {"tasks"},
        "validate": {"tasks", "id"},
        "submit": {"tasks", "id"},
        "inspect": {"key"},
        "branch": {"key"},
        "continue": {"key"},
    }
    require(
        op in OPERATIONS and doc.keys() == {"operation", "token"} | fields.get(op, set()),
        "operation or fields denied",
    )
    token = doc["token"]
    if op == "execute":
        with project.transaction(allow_empty=True) as s:
            authorize(s, token, op)
        return execute(project, token)
    with project.transaction(allow_empty=True) as s:
        scope = authorize(s, token, op)
        grant = scope["grant"]
        menu = scope["plan"]["tasks"]
        if op == "list":
            return {
                "grant": grant,
                "tasks": [entry(t) for t in menu],
                "submission": scope.get("submission"),
                "paused": scope["paused"],
            }
        if op in ("branch", "continue"):
            task = next((t for t in menu if t["key"] == doc["key"]), None)
            require(task and CHILDREN.get(task["kind"]) == op, "unknown child plan")
            return dict(
                entry(task),
                parameters=json.loads(task["input"]) if op == "branch" else {"step": task["step"]},
            )
        if op in ("propose", "estimate", "validate", "submit"):
            return admit(project, s, scope, op, doc)
        require(scope.get("submission"), "submit first")
        tasks = [dict(s.tasks[key], **row) for key, row in s.task_rows(grant["id"]).items()]
        if op == "inspect":
            task = next((t for t in tasks if t["key"] == doc["key"]), None)
            require(task, "unknown scoped task")
            return evidence(project, task)
        if op == "export":
            return report(project, scope, tasks)
        require(op in ("pause", "resume"), "operation denied")
        if scope["paused"] != (op == "pause"):
            s.record("research_pause", grant_id=grant["id"], paused=op == "pause")
        return {"paused": scope["paused"]}


def receive(project):
    raw = sys.stdin.buffer.read(65537)
    require(len(raw) <= 65536, "request exceeds 64 KiB")
    try:
        return request(project, json.loads(raw, object_pairs_hook=unique))
    except (RecursionError, UnicodeError) as exc:
        raise ValueError("invalid research document") from exc
