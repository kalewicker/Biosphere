"""Blocked 2 x 2 experiment with a frozen, separate confirmation cohort."""

import json
from fractions import Fraction
from math import comb

from . import branch, effects, replication
from .plan import digest, encode, integer, name, require, unique

PHASES = ("discovery", "confirmation")
CELLS = ("00", "01", "10", "11")


def stratum(config, moderator):
    value = config[moderator["field"]]
    require(type(value) is int, "expected integer baseline moderator")
    return "high" if value >= moderator["threshold"] else "low"


def plan(binary, task, registry, selector, design):
    require(isinstance(selector, dict) and set(selector) == {"environment"}, "expected environment")
    require(task["max_attempts"] == 1, "factorial owns attempt policy")
    require(
        isinstance(design, dict)
        and set(design) == {"node", "seed", "cohorts", "moderator", "step", "factors", "endpoint"}
        and len(encode(design)) <= 131072,
        "invalid factorial design",
    )
    seed = integer(design["seed"], 0, 2**63 - 1)
    recipe = json.loads(task["input"], object_pairs_hook=unique)
    require(
        isinstance(recipe, dict)
        and isinstance(recipe.get("config"), dict)
        and name(design["node"]) in recipe["config"],
        "unknown founder node",
    )
    moderator = design["moderator"]
    require(
        isinstance(moderator, dict)
        and set(moderator) == {"field", "threshold"}
        and type(moderator["threshold"]) is int,
        "invalid baseline moderator",
    )
    name(moderator["field"])
    cohorts = design["cohorts"]
    require(
        isinstance(cohorts, dict) and set(cohorts) == set(PHASES),
        "expected discovery and confirmation cohorts",
    )
    founders = {}
    resolution = {}
    for phase in PHASES:
        group = cohorts[phase]
        require(
            isinstance(group, dict)
            and 4 <= len(group) <= 12
            and not founders.keys() & group.keys(),
            "expected disjoint cohorts of 4 to 12 founders",
        )
        require(
            all(isinstance(c, dict) and moderator["field"] in c for c in group.values()),
            "missing moderator",
        )
        high = sum(stratum(c, moderator) == "high" for c in group.values())
        require(2 <= high <= len(group) - 2, "need two founders per stratum per cohort")
        founders.update(group)
        n = len(group)
        # Lower bounds before observing ties or zero differences.
        main = Fraction(2, 2**n)
        gap = Fraction(2 if high * 2 == n else 1, comb(n, high))
        resolution[phase] = {
            "min_sign_p": str(main),
            "min_moderation_p": str(gap),
            "holm_can_start": min(main, gap) <= Fraction(1, 120),
        }
    require(
        len({digest(c) for c in founders.values()}) == len(founders),
        "duplicate founder configuration",
    )
    endpoint = design["endpoint"]
    require(
        isinstance(endpoint, dict) and set(endpoint) == {"first", "last", "outcome"},
        "invalid endpoint",
    )
    factors = design["factors"]
    require(
        isinstance(factors, dict) and set(factors) == {"A", "B"}, "expected two factors A and B"
    )
    host, studies = replication.bind_founders(
        binary, task, registry, selector, recipe, dict(design, founders=founders)
    )
    ticks = set()
    for factor in factors.values():
        require(
            isinstance(factor, dict) and set(factor) == {"edit", "ticks"},
            "expected factor edit and ticks",
        )
        spec = dict(factor, step=design["step"], outcomes=[endpoint["outcome"]])
        branch.validate(task["plugin"], spec)
        require(ticks.isdisjoint(factor["ticks"]), "factor ticks overlap")
        ticks.update(factor["ticks"])
    first = integer(
        endpoint["first"], max(min(f["ticks"]) for f in factors.values()), recipe["stop"]
    )
    integer(endpoint["last"], first, recipe["stop"])
    study = digest(["factorial.v1", studies, design])
    jobs = []
    for phase in PHASES:
        for founder in sorted(cohorts[phase]):
            # Independent level flips preserve each factorial contrast up to sign.
            mask = int(digest(["factorial-order.v1", seed, phase, founder]), 16) % 4
            for slot in ("source", *CELLS, "sham"):
                arm = CELLS[int(slot, 2) ^ mask] if slot in CELLS else slot
                jobs.append(
                    {
                        "cohort": phase,
                        "founder": founder,
                        "slot": slot,
                        "arm": arm,
                        "run_id": digest([study, phase, founder, slot]),
                    }
                )
    task.update(
        resolution=resolution,
        factorial=design,
        study=study,
        step=design["step"],
        jobs=jobs,
        storage={
            "runs": len(jobs),
            "projected_bytes": len(jobs) * task["storage"]["projected_bytes"],
        },
    )
    return host


def schedules(factors):
    return {
        arm: {
            tick: factor["edit"]
            for level, factor in zip(bits, (factors["A"], factors["B"]))
            if level == "1"
            for tick in factor["ticks"]
        }
        for arm, bits in [(c, c) for c in CELLS] + [("sham", "11")]
    }


def run_block(task, folder, lease, binary, aid, jobs, report, seen):
    from .plugin import execute_one

    design = task["factorial"]
    phase, founder = jobs[0]["cohort"], jobs[0]["founder"]
    group = design["cohorts"][phase]
    recipe = replication.recipe_for(
        json.loads(task["input"]), dict(design, founders=group), founder
    )
    block = {
        "founder": founder,
        "stratum": stratum(group[founder], design["moderator"]),
        "assignment": {j["slot"]: j["arm"] for j in jobs if j["slot"] in CELLS},
        "error": None,
    }
    edits = schedules(design["factors"])
    cells = {}
    parent = None
    folder.mkdir(exist_ok=True)
    for job in jobs:
        arm = job["arm"]
        if parent is not None and parent["state"] != "completed":
            report["runs"].append(dict(job, state="unstarted", blocked_by=jobs[0]["run_id"]))
            continue
        plugin = task["plugin"]
        source = None
        if arm != "source":
            source = folder / "source"
            if edits[arm]:
                plugin = dict(
                    plugin,
                    probes={
                        str(t): {"edit": edit, "tick": t, "applied": arm != "sham"}
                        for t, edit in edits[arm].items()
                    },
                )
        single = dict(task, input=recipe, jobs=[job], plugin=plugin)
        record = execute_one(single, folder / arm, source, lease, binary, aid + "-" + arm)
        run = record["runs"][0]
        report["runs"].append(
            dict(job, state=run["state"], artifact=f"{folder.name}/{arm}/outcome.json")
        )
        report["attempts"].extend(record["attempts"])
        report["checkpoints"].extend(record["checkpoints"])
        if arm == "source":
            parent = run
            if record["failed"]:
                block["error"] = "source failed"
            else:
                restore = next(r for r in record["checkpoints"] if r["step"] == task["step"])
                block["restore"] = restore
                if restore["sha256"] in seen:
                    block["error"] = "duplicate founder checkpoint"
                seen.add(restore["sha256"])
        else:
            require(record["restore"] == block["restore"], "unmatched checkpoint")
            cells[arm] = run
            if record["failed"]:
                block["error"] = "cell or sham failed"
    if not block["error"]:
        try:
            branch.verify_cells(parent, task["step"], cells, edits)
            values = {arm: replication.endpoint_value(r, design) for arm, r in cells.items()}
            block["values"] = {k: str(v) for k, v in values.items()}
            simple, contrasts = effects.contrasts(values)
            block["simple_effects"] = {k: str(v) for k, v in simple.items()}
            block["effects"] = {k: str(v) for k, v in contrasts.items()}
        except ValueError as error:
            block["error"] = str(error)
    return block


def seal(path, value):
    from .plugin import publish

    if path.exists():
        require(
            digest(json.loads(path.read_bytes())) == digest(value), "factorial outcome mismatch"
        )
    else:
        publish(path, value)


def execute(task, out, lease, binary, aid):
    report = {
        "campaign_id": task["job"],
        "study_sha256": task["study"],
        "design": task["factorial"],
        "runs": [],
        "attempts": [],
        "checkpoints": [],
        "cohorts": {},
        "confirmed": None,
    }
    seen = set()
    for phase in PHASES:
        jobs = [j for j in task["jobs"] if j["cohort"] == phase]
        group = {
            "resolution": task["resolution"][phase],
            "planned": len(jobs) // 6,
            "blocks": [],
            "analysis": None,
            "valid": 0,
        }
        report["cohorts"][phase] = group
        if "matching_error" in report:
            report["runs"].extend(dict(j, state="unstarted") for j in jobs)
            continue
        for i in range(group["planned"]):
            suffix = f"{phase}-{i}"
            block = run_block(
                task,
                out / suffix,
                lease,
                binary,
                aid + "-" + suffix,
                jobs[i * 6 : i * 6 + 6],
                report,
                seen,
            )
            group["blocks"].append(block)
            group["valid"] += int(not block["error"])
        if group["valid"] == group["planned"]:
            group["analysis"] = effects.analyze(group["blocks"])
        else:
            report["matching_error"] = phase + " incomplete, inference withheld"
        seal(out / (phase + ".json"), {"study": task["study"], "cohort": group})
    if "matching_error" not in report:
        report["confirmed"] = effects.confirmed(*(report["cohorts"][p]["analysis"] for p in PHASES))
    require(
        [r["run_id"] for r in report["runs"]] == [j["run_id"] for j in task["jobs"]],
        "incomplete factorial denominator",
    )
    report["blocked"] = sum("blocked_by" in r for r in report["runs"])
    report["completed"] = sum(a["selected"] for a in report["attempts"])
    report["failed"] = len(report["attempts"]) - report["completed"]
    report["pending"] = len(report["runs"]) - len(report["attempts"])
    seal(out / "outcome.json", report)
    return report
