"""Predeclared founder blocks with exhaustive paired randomization inference."""

import json
from fractions import Fraction

from . import branch, environment
from .plan import digest, encode, integer, name, require, unique


def inference(differences):
    """Invert the two-sided sharp constant-shift test using nonempty subset means."""
    n = len(differences)
    require(2 <= n <= 12, "expected two to twelve pairs")
    subsets = [(Fraction(0), 0)]
    for d in differences:
        subsets += [(s + d, k + 1) for s, k in subsets]
    total = sum(differences, Fraction(0))
    extreme = sum(abs(total - 2 * s) >= abs(total) for s, _ in subsets)
    # For a shift below the observed mean, the lower tail counts subsets
    # with mean <= shift, plus the empty subset. Complementation doubles
    # that count. The upper endpoint follows by symmetry.
    rank = len(subsets) // 40
    interval = [None, None]
    if rank:
        means = sorted(s / k for s, k in subsets[1:])
        interval = [str(means[rank - 1]), str(means[-rank])]
    return {
        "pairs": n,
        "mean_difference": str(total / n),
        "assignments": len(subsets),
        "extreme": extreme,
        "two_sided_p": str(Fraction(extreme, len(subsets))),
        "constant_shift_95": interval,
    }


def recipe_for(recipe, design, founder):
    config = dict(recipe["config"])
    config[design["node"]] = design["founders"][founder]
    return encode(dict(recipe, config=config))


def bind_founders(binary, task, registry, selector, recipe, design):
    """Validate every founder against the same frozen environment bindings."""
    studies = {}
    for founder in sorted(design["founders"]):
        name(founder)
        parent = {"input": recipe_for(recipe, design, founder)}
        host = environment.plan(binary, parent, registry, selector)
        studies[founder] = parent["study"]
        if len(studies) == 1:
            task.update({key: parent[key] for key in ("profile", "plugin", "engine", "storage")})
        require(parent["plugin"] == task["plugin"], "founder changed bindings")
    return host, studies


def plan(binary, task, registry, selector, design):
    require(isinstance(selector, dict) and set(selector) == {"environment"}, "expected environment")
    require(
        isinstance(design, dict)
        and set(design) == {"seed", "node", "founders", "step", "ticks", "edit", "endpoint"},
        "invalid replication design",
    )
    require(task["max_attempts"] == 1, "replication owns attempt policy")
    require(len(encode(design)) <= 131072, "replication design exceeds 128 KiB")
    seed = integer(design["seed"], 0, 2**63 - 1)
    recipe = json.loads(task["input"], object_pairs_hook=unique)
    node = name(design["node"])
    require(
        isinstance(recipe, dict)
        and isinstance(recipe.get("config"), dict)
        and node in recipe["config"],
        "unknown founder node",
    )
    founders = design["founders"]
    require(
        isinstance(founders, dict)
        and 2 <= len(founders) <= 12
        and all(isinstance(c, dict) for c in founders.values())
        and len({digest(c) for c in founders.values()}) == len(founders),
        "expected 2 to 12 distinct founder configurations",
    )
    endpoint = design["endpoint"]
    require(
        isinstance(endpoint, dict) and set(endpoint) == {"outcome", "first", "last"},
        "invalid endpoint",
    )
    host, studies = bind_founders(binary, task, registry, selector, recipe, design)
    spec = {k: design[k] for k in ("step", "ticks", "edit")}
    spec["outcomes"] = [endpoint["outcome"]]
    source_size = task["storage"]["projected_bytes"]
    branch.plan(task, spec, {"kind": "study", "study": next(iter(studies.values()))})
    first = integer(endpoint["first"], design["ticks"][0], recipe["stop"])
    integer(endpoint["last"], first, recipe["stop"])
    study = digest(["replicate.v1", studies, design])
    jobs = []
    for founder in sorted(founders):
        flip = int(digest(["allocation.v1", seed, founder]), 16) % 2
        pair = ["control", "treatment"]
        if flip:
            pair.reverse()
        for slot, arm in zip(("source", "A", "B", "sham"), ["source", *pair, "sham"]):
            jobs.append(
                {
                    "founder": founder,
                    "slot": slot,
                    "arm": arm,
                    "run_id": digest([study, founder, slot]),
                }
            )
    size = source_size + task["storage"]["projected_bytes"]
    task.update(
        replication=design,
        study=study,
        jobs=jobs,
        storage={"runs": len(jobs), "projected_bytes": size * len(founders)},
    )
    return host


def endpoint_value(run, design):
    e = design["endpoint"]
    values = branch.values(run, e["outcome"])
    window = values[e["first"] - run["first"] : e["last"] - run["first"] + 1]
    require(len(window) == e["last"] - e["first"] + 1, "missing endpoint observations")
    return sum(window, Fraction(0)) / len(window)


def execute(task, out, lease, binary, aid):
    from .plugin import execute_one, publish

    design = task["replication"]
    recipe = json.loads(task["input"])
    report = {
        "campaign_id": task["job"],
        "study_sha256": task["study"],
        "design": design,
        "runs": [],
        "attempts": [],
        "checkpoints": [],
        "blocks": [],
        "inference": None,
        "pending": 0,
    }
    seen = set()
    for i, founder in enumerate(sorted(design["founders"])):
        jobs = task["jobs"][4 * i : 4 * i + 4]
        path = out / f"block-{i}"
        path.mkdir(exist_ok=True)
        base = dict(task, input=recipe_for(recipe, design, founder))
        prefix = f"{aid}-{i}"
        parent = execute_one(
            dict(base, jobs=jobs[:1]), path / "source", None, lease, binary, prefix + "-source"
        )
        block = {
            "founder": founder,
            "assignment": {j["slot"]: j["arm"] for j in jobs[1:3]},
            "difference": None,
            "error": None,
        }
        report["blocks"].append(block)
        records = [parent]
        if parent["failed"]:
            block["error"] = "source failed"
            report["pending"] += 3
            for job in jobs[1:]:
                report["runs"].append(dict(job, state="unstarted", blocked_by=jobs[0]["run_id"]))
        else:
            fork = branch.execute(
                dict(base, jobs=jobs[1:]), path, path / "source", lease, binary, prefix
            )
            records.append(fork)
            block["restore"] = fork["restore"]
            state = fork["restore"]["sha256"]
            if fork["failed"]:
                block["error"] = "arm failed"
            elif "matching_error" in fork:
                block["error"] = fork["matching_error"]
            elif state in seen:
                block["error"] = "duplicate founder checkpoint"
            else:
                endpoints = {r["arm"]: endpoint_value(r, design) for r in fork["runs"]}
                block["values"] = {arm: str(v) for arm, v in endpoints.items()}
                block["difference"] = str(endpoints["treatment"] - endpoints["control"])
            seen.add(state)
        for record in records:
            report["attempts"].extend(record["attempts"])
            report["checkpoints"].extend(record["checkpoints"])
            for run in record["runs"]:
                job = next(j for j in jobs if j["run_id"] == run["run_id"])
                report["runs"].append(
                    dict(job, state=run["state"], artifact=f"block-{i}/{job['arm']}/outcome.json")
                )
    require(
        {j["run_id"] for j in task["jobs"]} == {r["run_id"] for r in report["runs"]}
        and len(task["jobs"]) == len(report["runs"]),
        "incomplete founder accounting",
    )
    report["blocked"] = sum("blocked_by" in r for r in report["runs"])
    report["completed"] = sum(a["selected"] for a in report["attempts"])
    report["failed"] = len(report["attempts"]) - report["completed"]
    report["planned_pairs"] = len(report["blocks"])
    diffs = [Fraction(b["difference"]) for b in report["blocks"] if not b["error"]]
    report["valid_pairs"] = len(diffs)
    if len(diffs) == report["planned_pairs"]:
        report["inference"] = inference(diffs)
    else:
        report["matching_error"] = "incomplete founder set, inference withheld"
    sealed = out / "outcome.json"
    if sealed.exists():
        require(
            digest(json.loads(sealed.read_bytes())) == digest(report),
            "replication outcome mismatch",
        )
    else:
        publish(sealed, report)
    return report
