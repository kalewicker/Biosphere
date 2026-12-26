"""Bounded perturbations of tracked Life objects and their initial surroundings."""

import hashlib
import tempfile
from itertools import combinations
from pathlib import Path

from .attribution import MAX_TESTS, design, replay
from .object_attribution import observer
from .plan import digest, encode, require
from .provenance import load


def prepare(data, args, worker):
    plan, frames = design(data, args, worker)
    require(1 <= args.hold < len(frames), "hold must fit the post-edit observation window")
    members = {c["site"] for c in plan["candidates"]}
    outside = [j for j, v in enumerate(frames[0]) if v and j not in members]
    vacant = [j for j in plan["eligible_sites"] if not frames[0][j]] if args.probe_empty else []
    versions = {e["key"][2]: e for e in data["events"] if e["key"][0] == args.at}
    probes = [
        {
            "site": j,
            "event": versions[j]["id"],
            "entity": versions[j]["writes"][0].get("entity"),
            "value": frames[0][j],
        }
        for j in outside + vacant
    ]
    # Isolation is a separate initial condition with its own undamaged baseline.
    contexts = 2 if outside else 1
    tests = contexts * plan["tests"] + len(probes)
    require(tests <= MAX_TESTS, f"{tests} perturbations exceed the {MAX_TESTS} test limit")
    plan.update(
        format="biosphere.organization.v1",
        operation="member_removal_and_context_flips",
        hold=args.hold,
        exterior_live=outside,
        probe_empty=args.probe_empty,
        exterior_probes=probes,
        tests=tests,
        arms=contexts + 2 * tests,
    )
    return plan, frames


def outcome(plan, raw, observe):
    series, details = observe(raw)
    # Only an uninterrupted suffix counts. Missing links never restart.
    suffix = 0
    for _, match in reversed(series[1:]):
        if not match:
            break
        suffix += 1
    return {
        "trajectory_sha256": hashlib.sha256(raw).hexdigest(),
        "matches_path": all(v for _, v in series),
        "final_matching_frames": suffix,
        "sustained_from": series[-suffix][0] if suffix >= plan["hold"] else None,
        "first_break": details["first_break"],
        "exact_endpoint": details["exact_endpoint"],
        "footprint_mismatch_ticks": details["footprint_mismatch_ticks"],
    }


def influences(plan, baseline, raw):
    """Time-directed effects confined to later reference members, excluding the edit itself."""
    size = plan["target"]["width"] * plan["target"]["height"]
    rows = []
    for step, obs in enumerate(plan["target"]["reference"][1:], 1):
        missing = [
            j for j in obs["sites"] if baseline[step * size + j] and not raw[step * size + j]
        ]
        gained = [j for j in obs["sites"] if not baseline[step * size + j] and raw[step * size + j]]
        if missing or gained:
            rows.append({"tick": plan["at"] + step, "missing": missing, "gained": gained})
    return rows


def context(plan, initial, run, expected=None):
    observe = observer(plan, initial)
    baseline = run(initial, [])
    isolated = expected is None
    if not isolated:
        require(baseline == expected, "control diverged from trace")
    intact = outcome(plan, baseline, observe)
    require(isolated or intact["matches_path"], "detector control diverged from trace")
    members = [c["site"] for c in plan["candidates"]]
    ref = plan["target"]["reference"]

    def trial(group):
        sham = [{"site": j, "old": initial[j], "new": initial[j]} for j in group]
        require(run(initial, sham) == baseline, "organization sham diverged")
        raw = run(initial, [dict(edit, new=1 - edit["old"]) for edit in sham])
        row = outcome(plan, raw, observe)
        row.update(
            sites=list(group), sham_matched=True, member_effects=influences(plan, baseline, raw)
        )
        return row

    internal = []
    for order in (1, 2) if plan["pairs"] else (1,):
        for group in combinations(members, order):
            row = trial(group)
            # A return to the recorded path is interpretable as recovery only
            # when the undamaged arm in this context already followed that path.
            row["recovered"] = row["sustained_from"] is not None if intact["matches_path"] else None
            row["restored_sites"] = []
            if row["recovered"]:
                length = row["sustained_from"] - plan["at"] + 1
                row["restored_sites"] = [
                    j for j in group if all(j in obs["sites"] for obs in ref[:length])
                ]
            internal.append(row)
    external = [] if isolated else [trial([p["site"]]) for p in plan["exterior_probes"]]
    return {"intact": intact, "damage": internal, "exterior": external}


def recovery_counts(context):
    """Keep the denominator explicit, including damage with an invalid baseline."""
    counts = {}
    for order, label in ((1, "single"), (2, "pair")):
        rows = [r for r in context["damage"] if len(r["sites"]) == order]
        if rows:
            counts[label] = {
                "tested": len(rows),
                "assessable": sum(r["recovered"] is not None for r in rows),
                "recovered": sum(r["recovered"] is True for r in rows)
                if context["intact"]["matches_path"]
                else None,
            }
    return counts


def summarize(plan, native, isolated):
    singles = {r["sites"][0]: r for r in native["damage"] if len(r["sites"]) == 1}
    joint = [
        r["sites"]
        for r in native["damage"]
        if len(r["sites"]) == 2
        and not r["recovered"]
        and all(singles[j]["recovered"] for j in r["sites"])
    ]
    exterior = set(plan["exterior_live"])
    sensitive = [r["sites"][0] for r in native["exterior"] if not r["matches_path"]]
    # Conditional loss is directed: j may disrupt recovery from i even if i
    # has no measurable effect after j. Keep the second site's own outcome.
    conditional = []
    if plan["pairs"]:
        for row in native["damage"]:
            if len(row["sites"]) != 2 or row["recovered"]:
                continue
            a, b = row["sites"]
            for injury, second in ((a, b), (b, a)):
                if singles[injury]["recovered"]:
                    conditional.append(
                        {
                            "injury": injury,
                            "second_removal": second,
                            "second_alone_recovered": singles[second]["recovered"],
                        }
                    )
    comparison = {"status": "no_exterior_live_cells"}
    if isolated:
        if isolated["intact"]["matches_path"]:
            changes = [
                {"sites": a["sites"], "native": a["recovered"], "isolated": b["recovered"]}
                for a, b in zip(native["damage"], isolated["damage"], strict=True)
                if a["recovered"] != b["recovered"]
            ]
            comparison = {"status": "intact_path_preserved", "recovery_changes": changes}
        else:
            comparison = {"status": "intact_path_disrupted", "recovery_changes": None}
    return {
        "isolation": comparison,
        "recovery_counts": {
            "native": recovery_counts(native),
            "isolated": recovery_counts(isolated) if isolated else None,
        },
        "recovered_singles": [j for j, r in singles.items() if r["recovered"]],
        "restored_single_sites": [j for j, r in singles.items() if r["restored_sites"]],
        "joint_failures": joint if plan["pairs"] else None,
        "conditional_losses": conditional if plan["pairs"] else None,
        "member_influence": [
            {
                "removed": j,
                "affected": sorted(
                    {s for r in row["member_effects"] for s in r["missing"] if s != j}
                ),
            }
            for j, row in singles.items()
        ],
        "path_sensitive_removals": [j for j in sensitive if j in exterior],
        "path_sensitive_additions": [j for j in sensitive if j not in exterior]
        if plan["probe_empty"]
        else None,
    }


def execute(args):
    if args.export:
        require(not args.export.exists(), "organization export already exists")
    data = load(args.trace)
    worker = args.bin / "biosphere-life"
    plan, frames = prepare(data, args, worker)
    report = {"plan": plan, "plan_sha256": digest(plan), "preview": args.preview}
    require(
        args.expect_plan is None or args.expect_plan == report["plan_sha256"],
        "organization plan digest mismatch",
    )
    if not args.preview:
        with tempfile.TemporaryDirectory() as tmp:

            def run(initial, edits):
                return replay(
                    worker,
                    Path(tmp) / "arm.json",
                    data["origin"]["model"],
                    [initial, *frames[1:]],
                    edits,
                )

            native = context(plan, frames[0], run, b"".join(map(bytes, frames)))
            isolated = None
            if plan["exterior_live"]:
                cleared = frames[0].copy()
                for j in plan["exterior_live"]:
                    cleared[j] = 0
                isolated = context(plan, cleared, run)
            report.update(
                native=native, isolated=isolated, summary=summarize(plan, native, isolated)
            )
    report["sha256"] = digest(report)
    if args.export:
        with args.export.open("x") as f:
            f.write(encode(report) + "\n")
        return {k: v for k, v in report.items() if k not in ("native", "isolated")}
    return report
