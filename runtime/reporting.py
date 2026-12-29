"""Reconcile task attempts and their distinct engine runs before publishing a project."""

from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

from .plan import NATIVE, require


def cell(value):
    # Diagnostic text can include arbitrary worker output, including Markdown links.
    text = escape(" ".join(str(value).split()))
    for char in "\\|`[]*":
        text = text.replace(char, f"&#{ord(char)};")
    return text


def link(root, label, rel):
    path = root / rel
    require(
        path.is_file()
        and path.resolve() == root.resolve() / rel
        and ".." not in Path(rel).parts
        and not Path(rel).is_absolute(),
        "invalid report link " + rel,
    )
    return f"[{label}](../{quote(rel)})"


def reconcile(task, report, files):
    """One outcome per run. Retrying is a property of a run, never another outcome."""
    history = defaultdict(list)
    for row in report["attempts"]:
        history[row["run_id"]].append(row)
    runs = {r["run_id"]: r for r in report["runs"]}
    require(
        len(runs) == len(report["runs"]) and history.keys() <= runs.keys(), "invalid run roster"
    )
    if "jobs" in task:
        require(set(runs) == {j["run_id"] for j in task["jobs"]}, "planned run mismatch")
    chunks = defaultdict(list)
    for d in report.get("segments", []):
        for key, suffix in (("sha256", ".parquet"), ("csv_sha256", ".csv")):
            path = "segments/" + d[key] + suffix
            require(files.get(path) == d[key], "changed segment " + path)
            chunks[(d["run_id"], d["attempt_id"])].append(
                (f"{d['series']} {d['first']}–{d['last']} {suffix[1:]}", path)
            )
    counts = Counter(planned=len(runs))
    records = []
    for run, r in runs.items():
        seq = history[run]
        state = r["state"]
        counts["started"] += bool(seq)
        counts["retried"] += len(seq) > 1
        counts["attempts"] += len(seq)
        counts["failed_attempts"] += sum(a["state"] == "failed" for a in seq)
        require(
            state in {"unstarted", "pending", "completed", "failed", "stopped"}, "unknown run state"
        )
        require(sum(a["selected"] for a in seq) == int(state == "completed"), "wrong selected run")
        if not seq:
            require(state in {"unstarted", "pending"}, "missing run attempt")
            counts["unstarted"] += 1
            reason = "unstarted"
            if "blocked_by" in r:
                source = runs.get(r["blocked_by"])
                require(
                    source
                    and source["arm"] == "source"
                    and source["state"] == "failed"
                    and source["founder"] == r["founder"]
                    and source.get("cohort") == r.get("cohort"),
                    "invalid blocked parent",
                )
                counts["blocked"] += 1
                reason = "blocked by " + r["blocked_by"]
            records.append((run, None, reason, "missing", []))
            continue
        require(
            state == seq[-1]["state"] or (state == "pending" and seq[-1]["state"] == "failed"),
            "terminal attempt mismatch",
        )
        counts["censored" if state == "stopped" else state] += 1
        counts["invalid"] += state == "failed" and seq[-1]["reason"] == "invalid_output"
        for i, a in enumerate(seq, 1):
            require(
                a.get("ordinal", i) == i
                and a["selected"] == (a["state"] == "completed")
                and (i == len(seq) or a["state"] == "failed"),
                "invalid retry history",
            )
            links = []
            if "path" in a:
                base = a["path"] + "/"
                links.append(("start", base + "execution.json"))
                if "command" in a:
                    links.append(("command " + a["command"]["state"], base + "command.json"))
                if a.get("progress"):
                    path = base + "progress.json"
                    require(files.get(path) == a["progress"]["sha256"], "changed progress journal")
                    links.append(("progress", path))
                if base + "outcome.json" in files:
                    links.append(("outcome", base + "outcome.json"))
                if a["selected"] or (a["state"] == "stopped" and a["reason"] != "paused"):
                    path = base + "output/result.json"
                    require(files.get(path) == a["result_sha256"], "result digest mismatch")
                    if a["selected"]:
                        require(
                            r["source"] == a["path"] and r["value"] == a["value"], "wrong result"
                        )
                    links.append(("result" if a["selected"] else "prefix", path))
            if "artifact" in r:
                links.append(("record", r["artifact"]))
            links.extend(chunks.pop((run, a["attempt_id"]), []))
            require(all(path in files for _, path in links), "uncataloged report link")
            value = r.get("value", "see record") if a["selected"] else "missing"
            records.append((run, a, a["reason"] or a["state"], value, links))
    require(not chunks, "orphan observation segment")
    for key in (
        "blocked",
        "planned",
        "started",
        "completed",
        "failed",
        "retried",
        "failed_attempts",
        "pending",
        "stopped",
    ):
        expected = counts["censored" if key == "stopped" else key]
        if key == "pending":
            expected += counts["unstarted"]
        require(report.get(key, expected) == expected, "inconsistent run count " + key)
    return counts, records


def consolidate(root, snapshot, studies):
    tasks = snapshot["tasks"]
    attempts = [a for t in tasks.values() for a in t["attempts"]]
    task_counts = Counter(t["state"] for t in tasks.values())
    lines = [
        "",
        "## Project accounting",
        "",
        "| Tasks | Task attempts | Failed task attempts | Retried tasks |",
        "|---:|---:|---:|---:|",
        (
            f"| {len(tasks)} | {len(attempts)} | {sum(a['state'] == 'failed' for a in attempts)} "
            f"| {sum(len(t['attempts']) > 1 for t in tasks.values())} |"
        ),
        "",
        "Task states include " + ", ".join(f"{n} {k}" for k, n in sorted(task_counts.items())) + "."
        if tasks
        else "No tasks submitted.",
        "",
        "## Logical runs",
        "",
        (
            "Each engine run counts once per task. Censored runs reached a resource limit or an explicit pause. "
            "Invalid outputs are included in failed runs. Retries overlap final outcomes. "
            "Workflow units and task attempts are counted separately."
        ),
        "",
    ]
    keys = [
        "planned",
        "started",
        "completed",
        "censored",
        "failed",
        "invalid",
        "pending",
        "unstarted",
        "retried",
        "attempts",
        "failed_attempts",
    ]

    def table_row(name, counts):
        return "| " + " | ".join([name] + [str(counts[k]) for k in keys]) + " |"

    lines.extend(
        [
            table_row("Task", {k: k.replace("_", " ").capitalize() for k in keys}),
            table_row("---", dict.fromkeys(keys, "---:")),
        ]
    )
    totals = Counter()
    detail = []
    for key, t in tasks.items():
        if t["kind"] not in NATIVE:
            continue
        rows = [a for a in t["attempts"] if a["id"] in studies]
        require(len(rows) <= 1, "multiple engine campaigns for one task")
        if not rows:
            if t["kind"] == "fork" and not t["attempts"]:
                counts = Counter(planned=3, unstarted=3, blocked=len(t.get("blocked_arms", [])))
            elif "jobs" not in t or t["attempts"]:
                planned = len(t["jobs"]) if "jobs" in t else "unknown"
                detail.append(
                    f"**{key}** has no verified engine report yet. Planned runs {planned}. "
                    "Excluded from run totals."
                )
                continue
            else:
                counts = Counter(planned=len(t["jobs"]), unstarted=len(t["jobs"]))
        else:
            task_attempt = rows[0]
            counts, records = studies[task_attempt["id"]]
            folder = "attempts/" + task_attempt["id"] + "/result/"
            detail.extend(
                [
                    "",
                    f"### {key}",
                    "",
                    link(root, "Campaign record", task_attempt["report"]),
                    "",
                    "| Run | Engine attempt | State | Reason | Endpoint | Evidence |",
                    "|---|---|---|---|---|---|",
                ]
            )
            for run, a, reason, value, links in records:
                state = a["state"] if a else "unstarted"
                aid = a["attempt_id"] if a else "—"
                refs = " · ".join(link(root, cell(label), folder + path) for label, path in links)
                detail.append(
                    f"| `{run}` | `{aid}` | {state} | {cell(reason)} | {cell(value)} | {refs or '—'} |"
                )
        totals.update(counts)
        lines.append(table_row(key, counts))
    lines.extend([table_row("Total", totals), "", *detail])
    snapshot["blocked_runs"] = totals["blocked"]
    lines.extend(["", f"Dependencies blocked {totals['blocked']} unstarted intervention runs."])
    if attempts:
        lines.extend(
            [
                "",
                "## Task attempts",
                "",
                "| Task | Attempt | State | Recoveries | Selected |",
                "|---|---|---|---:|---|",
            ]
        )
        for key, t in tasks.items():
            for a in t["attempts"]:
                selected = "yes" if a["id"] == t.get("selected") else "no"
                lines.append(
                    f"| {key} | `{a['id']}` | {a['state']} | {a['recoveries']} | {selected} |"
                )
    return lines
