"""Matched counterfactual suffixes of a completed environment study."""

import json
from fractions import Fraction

from .exchange import quantity
from .plan import digest, integer, name, require

ARMS = ("control", "sham", "treatment")


def intervention_ticks(spec):
    return spec["ticks"] if "ticks" in spec else [spec["tick"]]


def plan(task, spec, parent):
    plugin = task["plugin"]
    require(parent["kind"] == "study", "fork a completed environment study")
    require(task["max_attempts"] == 1, "matched forks require one attempt")
    require(
        isinstance(spec, dict)
        and set(spec)
        in ({"step", "tick", "edit", "outcomes"}, {"step", "ticks", "edit", "outcomes"}),
        "invalid environment fork plan",
    )
    step = integer(spec["step"], 0, plugin["stop"] - 1)
    require(step % plugin["checkpoint_every"] == 0, "fork requires a recorded checkpoint")
    ticks = intervention_ticks(spec)
    require(
        isinstance(ticks, list)
        and 1 <= len(ticks) <= 16
        and [integer(t, step + 1, plugin["stop"]) for t in ticks] == sorted(set(ticks)),
        "expected increasing intervention ticks",
    )
    edit = spec["edit"]
    require(isinstance(edit, dict), "invalid fork edit")
    if set(edit) == {"node", "action"}:
        node = name(edit["node"])
        binding = plugin.get("assemblies", {}).get(node)
        require(
            binding and "intervention/" + name(edit["action"]) in binding["providers"],
            "unknown nested action",
        )
        require(
            all(tick % plugin["periods"][node] == 0 for tick in ticks),
            "edit requires a local update",
        )
    else:
        require(set(edit) == {"flow", "amount"}, "expected node action or flow amount")
        flow = plugin.get("flows", {}).get(name(edit["flow"]))
        require(
            flow and "amount" in flow and set(ticks) <= set(flow["ticks"]),
            "expected a scheduled amount",
        )
        require(
            quantity(edit["amount"]) > 0 and edit["amount"] != flow["amount"],
            "expected changed positive amount",
        )
    outcomes = spec["outcomes"]
    allowed = set(plugin["measurements"]) | {
        k for k, p in plugin["ports"].items() if p["type"] == "resource"
    }
    require(
        isinstance(outcomes, list)
        and 1 <= len(outcomes) <= 16
        and all(isinstance(k, str) and k in allowed for k in outcomes)
        and len(set(outcomes)) == len(outcomes),
        "invalid fork outcomes",
    )
    study = digest(["environment-fork.v1", parent["study"], spec])
    # Three sequential trajectories plus the combined report and its rebuildable copy.
    size = task["storage"]["projected_bytes"] + 2 * (plugin["stop"] * 32768 + 262144)
    task.update(
        branch=spec,
        step=step,
        study=study,
        jobs=[{"arm": arm, "run_id": digest([study, arm])} for arm in ARMS],
        storage={"runs": 3, "projected_bytes": 3 * size},
    )


def values(run, key):
    if key in run["series"]:
        return list(map(Fraction, run["series"][key]))
    ports = [run["initial_ports"]] + [event["ports"] for event in run["exchanges"]]
    return [quantity(p[key]["stock"] if isinstance(p[key], dict) else p[key]) for p in ports]


def compare(spec, runs, source):
    control, sham, treatment = runs
    first, tick = spec["step"], intervention_ticks(spec)[0]
    index = tick - first - 1
    reference = source["exchanges"][first:]
    require(digest(control["exchanges"]) == digest(reference), "control diverged from parent")
    for key, baseline in source["series"].items():
        require(
            control["series"][key] == sham["series"][key] == baseline[first:]
            and treatment["series"][key][: index + 1] == baseline[first:tick],
            "unmatched measurement series",
        )
    traces = []
    probes = []
    for arm in (sham, treatment):
        trace = list(arm["exchanges"])
        require(
            [e["tick"] for e in trace if "probe" in e] == intervention_ticks(spec),
            "wrong intervention schedule",
        )
        candidates = []
        for when in intervention_ticks(spec):
            pos = when - first - 1
            event = dict(trace[pos])
            probe = event.pop("probe", None)
            require(
                probe
                and probe["tick"] == when
                and probe["applied"] == (arm is treatment)
                and probe["edit"] == spec["edit"],
                "missing intervention receipt",
            )
            # Later candidates see states that may already differ due to treatment.
            if (
                pos == 0
                or treatment["exchanges"][pos - 1]["state_sha256"]
                == reference[pos - 1]["state_sha256"]
            ):
                candidates.append(probe["candidate"])
            trace[pos] = event
        traces.append(trace)
        probes.append(candidates)
    require(digest(traces[0]) == digest(reference), "sham diverged from control")
    require(digest(traces[1][:index]) == digest(reference[:index]), "pre-intervention divergence")
    require(probes[0] == probes[1], "unmatched intervention candidates")
    contrasts = {}
    for key in spec["outcomes"]:
        c, s, t = [values(r, key) for r in runs]
        require(
            c == s == values(source, key)[first:] and c[: index + 1] == t[: index + 1],
            "unmatched observations",
        )
        delta = [a - b for a, b in zip(t, c)]
        contrasts[key] = {
            "final": {arm: str(v[-1]) for arm, v in zip(ARMS, (c, s, t))},
            "treatment_minus_control": list(map(str, delta)),
            "first_difference": next((first + i for i, d in enumerate(delta) if d), None),
        }
    return contrasts


def execute(task, out, source, lease, binary, aid):
    from .plugin import execute_one, publish

    spec = task["branch"]
    reports = []
    for job in task["jobs"]:
        arm = job["arm"]
        plugin = task["plugin"]
        if arm != "control":
            plugin = dict(
                plugin,
                probes={
                    str(tick): {"tick": tick, "edit": spec["edit"], "applied": arm == "treatment"}
                    for tick in intervention_ticks(spec)
                },
            )
        single = dict(task, plugin=plugin, jobs=[job])
        report = execute_one(single, out / arm, source, lease, binary, aid + "-" + arm)
        report["runs"][0]["arm"] = arm
        reports.append(report)
    reports.sort(key=lambda r: ARMS.index(r["runs"][0]["arm"]))
    restore = reports[0]["restore"]
    require(all(r["restore"] == restore for r in reports), "unmatched source checkpoints")
    result = dict(reports[0], branch=spec, contrasts=None)
    for key in ("runs", "attempts", "checkpoints"):
        result[key] = [item for r in reports for item in r[key]]
    result["failed"] = sum(r["failed"] for r in reports)
    result["completed"] = len(ARMS) - result["failed"]
    if not result["failed"]:
        parent = json.loads((source / "outcome.json").read_bytes())
        try:
            result["contrasts"] = compare(spec, result["runs"], parent["runs"][0])
        except ValueError as error:
            result["matching_error"] = str(error)
    sealed = out / "outcome.json"
    if sealed.exists():
        require(digest(json.loads(sealed.read_bytes())) == digest(result), "fork outcome mismatch")
    else:
        publish(sealed, result)
    return result
