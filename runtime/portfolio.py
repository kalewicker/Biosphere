"""Budgeted exploratory portfolios with count-contingent finite-horizon planning."""

import math
from collections import Counter
from itertools import product
from pathlib import Path

from . import allocation, calibration, factorial, power, sequential
from .plan import compile_document, digest, integer, name, require


def compile_portfolio(binary, path):
    config = sequential.load(path)
    require(
        isinstance(config, dict)
        and set(config) == {"questions", "horizon", "max_ticks", "tick_price"},
        "invalid portfolio",
    )
    horizon = integer(config["horizon"], 1, 3)
    cap = integer(config["max_ticks"])
    price = power.number(config["tick_price"], 0, 1e12)
    questions = config["questions"]
    require(
        isinstance(questions, list) and 1 <= len(questions) <= 8, "expected one to eight questions"
    )
    plans = []
    menu = []
    policies = {}
    seen = {}
    protocols = set()
    for q in questions:
        require(
            isinstance(q, dict)
            and set(q)
            == {"id", "weight", "manifest", "designs", "term", "effect_scale", "effect_weight"},
            "invalid portfolio question",
        )
        key = name(q["id"])
        require(key not in policies, "duplicate question")
        weight = power.number(q["weight"], 1e-12, 1e12)
        policy = {
            "effect_scale": q["effect_scale"],
            "effect_weight": q["effect_weight"],
            "tick_price": price,
        }
        allocation.validate(policy)
        manifest = (path.parent / q["manifest"]).resolve()
        doc = sequential.load(manifest)
        require(
            isinstance(doc, dict) and isinstance(doc["tasks"], list) and len(doc["tasks"]) == 1,
            "expected one task template",
        )
        item = doc["tasks"][0]
        require(
            item["kind"] in ("replicate", "factorial") and "forecast" not in item,
            "expected fresh pilot template",
        )
        paired = item["kind"] == "replicate"
        require(paired or horizon <= 2, "factorial portfolios support at most two steps")
        require(
            q["term"] in (("paired",) if paired else calibration.TERMS),
            "expected a founder contrast",
        )
        require(
            isinstance(q["designs"], list) and q["designs"] and len(plans) + len(q["designs"]) <= 8,
            "expected one to eight total batches",
        )
        protocol = None
        for design in q["designs"]:
            variant = dict(item, plan=str(path.parent / design))
            plan = compile_document(
                manifest, binary, dict(doc, name=f"batch{len(plans) + 1:02}", tasks=[variant])
            )
            require(not plans or plan["limits"] == plans[0]["limits"], "portfolio limits differ")
            t = plan["tasks"][0]
            signature = calibration.protocol(t)
            require(protocol is None or protocol == signature, "question protocol mismatch")
            protocol = signature
            ids = calibration.founders(t)
            require(
                not ids.keys() & seen.keys() and set(ids.values()).isdisjoint(seen.values()),
                "reused portfolio founder",
            )
            seen.update(ids)
            size = sequential.counts(t)
            counts = (size["paired"], 0) if paired else (size["low"], size["high"])
            cost = power.cost(
                t, variant, plan["limits"], {"paired" if paired else "total": counts}, cap
            )
            require(not (set(cost["blocked"]) - {"max_ticks"}), "portfolio batch exceeds resources")
            discovery = size
            if not paired:
                d = calibration.design(t)
                discovery = dict(
                    Counter(
                        factorial.stratum(c, d["moderator"])
                        for c in d["cohorts"]["discovery"].values()
                    )
                )
            menu.append(
                {
                    "task": t["key"],
                    "question": key,
                    "counts": size,
                    "discovery": discovery,
                    "ticks": cost["ticks"],
                    "disk_mib": plan["reserved_mib"],
                    "plan_sha256": digest(plan),
                }
            )
            plans.append(plan)
        require((protocol, q["term"]) not in protocols, "duplicate research question")
        protocols.add((protocol, q["term"]))
        policies[key] = dict(
            policy, weight=weight, term=q["term"], labels=sorted(size), protocol=protocol
        )
    reg = {
        "method": "portfolio.v1",
        "config": str(path),
        "inputs_sha256": digest(config),
        "limits": plans[0]["limits"],
        "questions": policies,
        "batches": menu,
        "max_ticks": cap,
        "horizon": horizon,
    }
    return reg, plans


def outcomes(models, batch):
    """Predict attempted and valid counts. Incomplete discovery blocks confirmation."""
    labels = sorted(models)
    discovery = tuple(batch["discovery"][s] for s in labels)
    total = tuple(batch["counts"][s] for s in labels)

    def draws(counts, prior):
        probabilities = [
            allocation.predictive(models[s]["a"] + k, models[s]["b"], n)
            for s, k, n in zip(labels, prior, counts)
        ]
        for valid in product(*(range(n + 1) for n in counts)):
            yield math.prod(p[k] for p, k in zip(probabilities, valid)), valid

    for prob, valid in draws(discovery, (0,) * len(labels)):
        if valid != discovery or total == discovery:
            yield prob, discovery, valid
        else:
            remaining = tuple(n - k for n, k in zip(total, valid))
            for conditional, more in draws(remaining, valid):
                yield prob * conditional, total, tuple(a + b for a, b in zip(valid, more))


def update(models, attempted, valid):
    # Average over unknown future contrast magnitudes conditional on valid counts.
    result = {}
    for label, n, k in zip(sorted(models), attempted, valid):
        m = models[label]
        a, b = m["a"] + k, m["b"] + n - k
        result[label] = {
            "a": a,
            "b": b,
            "mass": m["mass"] + k,
            "completion_variance": allocation.variance(a, b),
            "mean_variance": m["mean_variance"] * m["mass"] / (m["mass"] + k),
        }
    return result


def compare(policies, models, menu, ticks, disk, depth, root=True):
    """Back up continuation values. Fixed schedules must agree across all outcomes."""
    rows = []
    fixed = {(): 0.0}
    for batch in menu:
        if not depth or batch["ticks"] > ticks or batch["disk_mib"] > disk:
            continue
        key = batch["question"]
        task = batch["task"]
        policy = policies[key]
        score = allocation.value(models[key], batch, policy)
        immediate = policy["weight"] * score["evsi"] - score["price"]
        adaptive = greedy = immediate
        follow = Counter()
        branches = []
        suffixes = Counter()
        rest = [b for b in menu if b["task"] != task]
        if depth > 1 and rest:
            for p, attempted, valid in outcomes(models[key], batch):
                future = dict(models)
                future[key] = update(models[key], attempted, valid)
                child = compare(
                    policies,
                    future,
                    rest,
                    ticks - batch["ticks"],
                    disk - batch["disk_mib"],
                    depth - 1,
                    False,
                )
                adaptive += p * child["adaptive"]["net"]
                greedy += p * child["greedy"]["net"]
                follow[child["adaptive"]["task"] or "stop"] += p
                if root:
                    labels = sorted(models[key])
                    branches.append(
                        {
                            "probability": p,
                            "attempted": dict(zip(labels, attempted)),
                            "valid": dict(zip(labels, valid)),
                            "next": child["adaptive"]["task"],
                        }
                    )
                for suffix, net in child["schedules"].items():
                    suffixes[suffix] += p * net
        # A probability summed over many paths can round slightly above one.
        total_probability = math.fsum(follow.values())
        fixed[(task,)] = immediate
        for suffix, net in suffixes.items():
            fixed[(task, *suffix)] = immediate + net
        rows.append(
            {
                "task": task,
                "question": key,
                "immediate": immediate,
                "net": adaptive,
                "greedy": greedy,
                "ticks": batch["ticks"],
                "disk_mib": batch["disk_mib"],
                "next_probability": {k: v / total_probability for k, v in follow.items()},
                "branches": branches,
            }
        )
    stop = {"task": None, "net": 0.0}

    def choose(metric):
        best = min(
            rows, key=lambda r: (-r[metric], r["ticks"], r["disk_mib"], r["task"]), default=None
        )
        if best is None or best[metric] <= 0:
            return stop
        return {"task": best["task"], "net": best["net" if metric == "net" else "greedy"]}

    result = {"adaptive": choose("net"), "greedy": choose("immediate")}
    if not root:
        return dict(result, schedules=fixed)
    schedule = min(fixed, key=lambda seq: (-fixed[seq], len(seq), seq))
    return dict(result, candidates=rows, fixed={"tasks": list(schedule), "net": fixed[schedule]})


def decide(reg, keys, project=None):
    models = {}
    evidence = {}
    used = [b for b in reg["batches"] if b["task"] in keys]
    for key, policy in reg["questions"].items():
        tasks = [b["task"] for b in used if b["question"] == key]
        pilot = calibration.fit(project, tasks) if tasks else None
        if pilot:
            evidence[key] = {"pilot_sha256": digest(pilot), "states": pilot["states"]}
        models[key] = {
            s: allocation.posterior(
                pilot["strata"][s] if pilot else {"attempted": 0, "vectors": []},
                policy["term"],
                policy["effect_scale"],
            )
            for s in policy["labels"]
        }
    ticks = sum(b["ticks"] for b in used)
    disk = sum(b["disk_mib"] for b in used)
    remaining = [b for b in reg["batches"] if b["task"] not in keys]
    depth = reg["horizon"] - len(keys)
    result = compare(
        reg["questions"],
        models,
        remaining,
        reg["max_ticks"] - ticks,
        reg["limits"]["disk_mib"] - disk,
        depth,
    )
    result["spending"] = {
        k: {
            "ticks": sum(b["ticks"] for b in used if b["question"] == k),
            "disk_mib": sum(b["disk_mib"] for b in used if b["question"] == k),
        }
        for k in reg["questions"]
    }
    result["blocked"] = {
        b["task"]: [
            reason
            for reason, condition in (
                ("ticks", ticks + b["ticks"] > reg["max_ticks"]),
                ("disk", disk + b["disk_mib"] > reg["limits"]["disk_mib"]),
                ("horizon", depth == 0),
            )
            if condition
        ]
        for b in remaining
    }
    result["blocked"] = {k: v for k, v in result["blocked"].items() if v}
    selected = result["adaptive"]["task"]
    status = "continue" if selected else "low_value" if result["candidates"] else "exhausted"
    return dict(
        result,
        look=len(keys),
        decision=status,
        next_task=selected,
        charged_ticks=ticks,
        charged_disk_mib=disk,
        posterior=models,
        evidence=evidence,
    )


def register(project, path, preview):
    reg, plans = compile_portfolio(project.binary, path.resolve())
    decision = decide(reg, [])
    if not preview:
        with project.transaction(True) as state:
            require(not state.tip, "portfolio requires an empty project")
            state.record("sequence", registration=reg)
            sequential.record(state, decision, plans)
    return {"registration": reg, "decision": decision}


def advance(project, state, keys):
    reg, plans = compile_portfolio(project.binary, Path(state.sequence["config"]))
    require(digest(reg) == digest(state.sequence), "registered portfolio inputs changed")
    decision = decide(reg, keys, project)
    with project.transaction() as current:
        require(current.tip == state.tip, "project changed during review")
        if current.looks[-1]["look"] == len(keys):
            require(digest(current.looks[-1]) == digest(decision), "portfolio decision changed")
        else:
            sequential.record(current, decision, plans)
    return decision
