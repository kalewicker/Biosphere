"""Disposable project views. Keep workflow units distinct from scientific replicates."""

import json
import os
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from . import reporting
from .adapters import evidence, read_json, report_path
from .plan import NATIVE, digest, encode, file_id, require

SCHEMA = """
CREATE TABLE snapshot(head TEXT);
CREATE TABLE planned(task TEXT,run TEXT,details TEXT,PRIMARY KEY(task,run));
CREATE TABLE tasks(name TEXT PRIMARY KEY,campaign TEXT,job TEXT UNIQUE,experiment TEXT,kind TEXT,state TEXT,selected TEXT,details TEXT);
CREATE TABLE attempts(id TEXT PRIMARY KEY,task TEXT,state TEXT,details TEXT);
CREATE TABLE artifacts(attempt TEXT,path TEXT,sha256 TEXT,PRIMARY KEY(attempt,path));
CREATE TABLE checkpoints(attempt TEXT,run TEXT,engine_attempt TEXT,step INTEGER,sha256 TEXT,manifest_sha256 TEXT,PRIMARY KEY(attempt,run,engine_attempt,step));
CREATE TABLE runs(attempt TEXT,unit TEXT,run TEXT,state TEXT,details TEXT,PRIMARY KEY(attempt,unit,run));
CREATE TABLE measurements(attempt TEXT,run TEXT,tick INTEGER,name TEXT,type TEXT,value TEXT,PRIMARY KEY(attempt,run,tick,name));
CREATE TABLE dated_events(attempt TEXT,run TEXT,tick INTEGER,ordinal INTEGER,kind TEXT,value INTEGER,PRIMARY KEY(attempt,run,tick,ordinal));
CREATE TABLE decisions(attempt TEXT,run TEXT,tick INTEGER,details TEXT,PRIMARY KEY(attempt,run,tick));
CREATE TABLE rule_proposals(attempt TEXT,run TEXT,tick INTEGER,law TEXT,accepted INTEGER,details TEXT,PRIMARY KEY(attempt,run,law));
CREATE TABLE exchanges(attempt TEXT,run TEXT,tick INTEGER,details TEXT,PRIMARY KEY(attempt,run,tick));
CREATE TABLE transfers(attempt TEXT,run TEXT,tick INTEGER,source TEXT,target TEXT,unit TEXT,requested TEXT,accepted TEXT,PRIMARY KEY(attempt,run,tick,target));
CREATE TABLE boundary_flows(attempt TEXT,run TEXT,tick INTEGER,id TEXT,kind TEXT,enabled INTEGER,debit TEXT,credit TEXT,spent TEXT,details TEXT,PRIMARY KEY(attempt,run,tick,id));
CREATE TABLE subworld_events(attempt TEXT,run TEXT,tick INTEGER,identity TEXT,action TEXT,details TEXT,PRIMARY KEY(attempt,run,identity,action,tick));
CREATE TABLE nested_decisions(attempt TEXT,run TEXT,tick INTEGER,node TEXT,local_tick INTEGER,details TEXT,PRIMARY KEY(attempt,run,tick,node));
CREATE TABLE state_views(attempt TEXT,run TEXT,tick INTEGER,schema TEXT,bits TEXT,PRIMARY KEY(attempt,run,tick));
CREATE TABLE factorial_blocks(attempt TEXT,cohort TEXT,founder TEXT,stratum TEXT,details TEXT,PRIMARY KEY(attempt,cohort,founder));
CREATE TABLE factorial_tests(attempt TEXT,cohort TEXT,term TEXT,estimate TEXT,holm_p TEXT,details TEXT,PRIMARY KEY(attempt,cohort,term));
CREATE TABLE founder_pairs(attempt TEXT,founder TEXT,difference TEXT,details TEXT,PRIMARY KEY(attempt,founder));
CREATE TABLE inference(attempt TEXT PRIMARY KEY,details TEXT);
CREATE TABLE contrasts(attempt TEXT,name TEXT,first_difference INTEGER,details TEXT,PRIMARY KEY(attempt,name));
CREATE TABLE gaps(attempt TEXT,run TEXT,details TEXT,PRIMARY KEY(attempt,run));
CREATE TABLE run_attempts(attempt TEXT,run TEXT,id TEXT,state TEXT,selected INTEGER,details TEXT,PRIMARY KEY(attempt,id));
CREATE UNIQUE INDEX one_result ON run_attempts(attempt,run) WHERE selected=1;
"""


def rows(kind, root, report):
    if kind in NATIVE:
        for r in report["runs"]:
            yield "run", r["run_id"], r["state"], r
    elif kind in ("observe", "evaluate"):
        for r in report["runs"]:
            yield "series", r["run"], "measured", r
    elif kind == "discovery":
        with closing(
            sqlite3.connect((root / "archive.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as db:
            for (data,) in db.execute(
                "SELECT payload FROM events WHERE kind IN ('result','blocked') ORDER BY seq"
            ):
                r = json.loads(data)
                r.pop("data", None)
                yield "trial", r["id"], r["status"], r
    elif kind == "neural":
        for r in read_json(root / "founders.json"):
            yield "arm/founder", f"{r['arm']}/{r['founder']}", "scored", r
    elif kind == "learner":
        for policy, record in report["resets"].items():
            yield "reset", policy, "verified", record
    elif kind == "mesh":
        failure = report["failure"]
        yield (
            "mesh",
            report["state_sha256"],
            "stopped" if failure else "completed",
            {
                "tick": report["state"]["tick"],
                "passes": len(report["passes"]),
                "area": sum(report["geometry"]["areas"]),
                "failure": {
                    k: failure[k]
                    for k in ("tick", "iteration", "group", "face_mask", "edge_mask", "vertex_mask")
                }
                if failure
                else None,
            },
        )
    elif kind == "symbolic":
        yield (
            "term",
            report["state_sha256"],
            "normal" if report["normal"] else "stopped",
            {
                k: report[k]
                for k in ("model", "reason", "reductions", "work", "depth", "occurrences")
            },
        )
    elif kind == "resource_panel":
        for trial in report["trials"]:
            yield trial["branch"], trial["id"], "measured", trial
    elif kind == "coupled":
        for arm, r in report.items():
            yield "arm", arm, "measured", r
    elif kind == "specimens":
        for key, r in report["detectors"].items():
            yield "detector", key, "measured", r
        for i, r in enumerate(report["field"]):
            yield "field assay", str(i), "measured", r
    elif kind == "distributed":
        run_ids = {a["attempt"]: a["run"] for a in report["attempts"]}
        for r in report["trials"]:
            run = run_ids[r["accepted"]]
            require(
                all(run_ids[key] == run for key in r["attempts"]), "worker run identity mismatch"
            )
            yield "scene", run, r["state"], r


def rebuild_result(binary, root, t, attempt, lease):
    """Rebuild derived reports before computing the availability of dependent forks."""
    require(digest(evidence(root, True)) == attempt["evidence"], "changed evidence for " + t["key"])
    if "plugin" in t:
        from . import plugin

        plugin.rebuild(root)
    else:
        proc = subprocess.run(
            [binary / "biosphere", "reindex", root],
            capture_output=True,
            check=False,
            pass_fds=(lease,),
        )
        require(proc.returncode in (0, 1), "engine reindex failed for " + t["key"])


def index_result(db, folder, t, a, studies):
    kind = t["kind"]
    aid = a["id"]
    root = folder / "result"
    files = evidence(root, kind in NATIVE)
    require(digest(files) == a["evidence"], "changed evidence for " + t["key"])
    path = report_path(t)
    require(file_id(root / path) == a["report_sha256"], "changed report for " + t["key"])
    files[path] = a["report_sha256"]
    db.executemany("INSERT INTO artifacts VALUES(?,?,?)", ((aid, p, h) for p, h in files.items()))
    report = read_json(root / path)
    if kind in NATIVE:
        studies[aid] = reporting.reconcile(t, report, files)
        a["engine_campaign"] = report["campaign_id"]
        a["study_sha256"] = report["study_sha256"]
        for entry in report.get("checkpoints", []):
            db.execute(
                "INSERT INTO checkpoints VALUES(?,?,?,?,?,?)",
                (
                    aid,
                    entry["run_id"],
                    entry["attempt_id"],
                    entry.get("step", entry.get("batch")),
                    entry["sha256"],
                    entry["manifest_sha256"],
                ),
            )
        if "restore" in report:
            a["restore"] = report["restore"]
    elif kind == "distributed":
        a["engine_campaign"] = report["config"]["campaign"]
    counts = {}
    if kind == "factorial":
        for phase, group in report["cohorts"].items():
            counts[phase + " planned"] = group["planned"]
            counts[phase + " valid"] = group["valid"]
            db.executemany(
                "INSERT INTO factorial_blocks VALUES(?,?,?,?,?)",
                ((aid, phase, b["founder"], b["stratum"], encode(b)) for b in group["blocks"]),
            )
            if group["analysis"] is not None:
                db.executemany(
                    "INSERT INTO factorial_tests VALUES(?,?,?,?,?,?)",
                    (
                        (aid, phase, k, v["estimate"], v["holm_p"], encode(v))
                        for k, v in group["analysis"]["tests"].items()
                    ),
                )
        if report["confirmed"] is not None:
            counts["confirmed effects"] = len(report["confirmed"])
    if kind == "replicate":
        counts["planned pairs"] = report["planned_pairs"]
        counts["valid pairs"] = report["valid_pairs"]
        db.executemany(
            "INSERT INTO founder_pairs VALUES(?,?,?,?)",
            ((aid, b["founder"], b["difference"], encode(b)) for b in report["blocks"]),
        )
        if report["inference"] is not None:
            a["inference"] = report["inference"]
            db.execute("INSERT INTO inference VALUES(?,?)", (aid, encode(report["inference"])))
    if "branch" in t and report.get("contrasts"):
        for key, contrast in report["contrasts"].items():
            db.execute(
                "INSERT INTO contrasts VALUES(?,?,?,?)",
                (aid, key, contrast["first_difference"], encode(contrast)),
            )
        counts["contrasts"] = len(report["contrasts"])
    for unit, key, state, r in rows(kind, root, report):
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (aid, unit, key, state, encode(r)))
        if "plugin" in t and state == "completed":
            if t["profile"] == "events":
                db.executemany(
                    "INSERT INTO dated_events VALUES(?,?,?,?,?,?)",
                    (
                        (aid, key, e["tick"], e["ordinal"], e["kind"], e["value"])
                        for e in r["events"]
                    ),
                )
                counts["dated_events"] = len(r["events"])
            grouped = kind in ("replicate", "factorial")
            if grouped:
                r = read_json(root / r["artifact"])["runs"][0]
            if "measurements" in report or grouped:
                metrics = t["plugin"]["measurements"] if grouped else report["measurements"]
                series = r["series"]
                db.executemany(
                    "INSERT INTO decisions VALUES(?,?,?,?)",
                    ((aid, key, event["tick"], encode(event)) for event in r.get("decisions", [])),
                )
                if "exchanges" in r:
                    counts["exchanges"] = counts.get("exchanges", 0) + len(r["exchanges"])
                    counts["transfers"] = counts.get("transfers", 0) + sum(
                        len(e["transfers"]) for e in r["exchanges"]
                    )
                for decision in r.get("rule_registry", {}).get("journal", []):
                    db.execute(
                        "INSERT INTO rule_proposals VALUES(?,?,?,?,?,?)",
                        (
                            aid,
                            key,
                            decision["tick"],
                            decision["law"],
                            decision["accepted"],
                            encode(decision),
                        ),
                    )
                    counts["rule_proposals"] = counts.get("rule_proposals", 0) + 1
                for event in r.get("exchanges", []):
                    db.execute(
                        "INSERT INTO exchanges VALUES(?,?,?,?)",
                        (aid, key, event["tick"], encode(event)),
                    )
                    for item in event.get("subworlds", {}).get("events", []):
                        db.execute(
                            "INSERT INTO subworld_events VALUES(?,?,?,?,?,?)",
                            (aid, key, event["tick"], item["id"], item["action"], encode(item)),
                        )
                        counts["subworld events"] = counts.get("subworld events", 0) + 1
                    for flow in event.get("flows", []):
                        db.execute(
                            "INSERT INTO boundary_flows VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (
                                aid,
                                key,
                                event["tick"],
                                flow["id"],
                                flow["kind"],
                                flow["enabled"],
                                flow["debit"],
                                flow["credit"],
                                flow["spent"],
                                encode(flow),
                            ),
                        )
                        counts["boundary flows"] = counts.get("boundary flows", 0) + 1
                    for alias, child in event.get("assemblies", {}).items():
                        if child["decision"] is not None:
                            db.execute(
                                "INSERT INTO nested_decisions VALUES(?,?,?,?,?,?)",
                                (
                                    aid,
                                    key,
                                    event["tick"],
                                    alias,
                                    child["decision"]["tick"],
                                    encode(child["decision"]),
                                ),
                            )
                            counts["nested decisions"] = counts.get("nested decisions", 0) + 1
                    db.executemany(
                        "INSERT INTO transfers VALUES(?,?,?,?,?,?,?,?)",
                        (
                            (
                                aid,
                                key,
                                event["tick"],
                                row["source"],
                                row["target"],
                                row["unit"],
                                row["requested"],
                                row["accepted"],
                            )
                            for row in event["transfers"]
                        ),
                    )
            elif "measurement" in report:
                metric = report["measurement"]
                metrics = {metric["name"]: metric["type"]}
                series = {metric["name"]: r["samples"]}
            else:
                metrics = series = {}
            # Decimal text preserves unsigned values above the SQLite signed limit.
            db.executemany(
                "INSERT INTO measurements VALUES(?,?,?,?,?,?)",
                (
                    (aid, key, tick, alias, metrics[alias], str(value))
                    for alias, values in series.items()
                    for tick, value in enumerate(values, r["first"])
                ),
            )
            db.executemany(
                "INSERT INTO state_views VALUES(?,?,?,?,?)",
                (
                    (aid, key, f["tick"], t["plugin"]["state_schema"], f["bits"])
                    for f in r.get("views", [])
                ),
            )
        label = unit + " " + state
        counts[label] = counts.get(label, 0) + 1
    if kind in NATIVE:
        attempts = [
            (aid, r["run_id"], r["attempt_id"], r["state"], r["selected"], encode(r))
            for r in report["attempts"]
        ]
        require(sum(row[4] for row in attempts) == report["completed"], "selection mismatch")
    elif kind == "distributed":
        accepted = {r["accepted"] for r in report["trials"]}
        attempts = [
            (aid, r["run"], r["attempt"], r["state"], r["attempt"] in accepted, encode(r))
            for r in report["attempts"]
        ]
    else:
        attempts = []
    db.executemany("INSERT INTO run_attempts VALUES(?,?,?,?,?,?)", attempts)
    if kind == "discovery":
        counts["unstarted"] = report["counts"]["unstarted"]
    if attempts:
        counts["attempts"] = len(attempts)
    return counts


def publish(root, snapshot):
    studies = {}
    lines = [
        "# Campaign project",
        "",
        f"Journal head `{snapshot['head']}`",
        "",
        f"Reserved {snapshot['reserved_mib']} of {snapshot['limits']['disk_mib']} MiB."
        + (" Storage reservation warning." if snapshot["budget_warning"] else ""),
        "",
        "| Task | Profile | State | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp)
        with closing(sqlite3.connect(staging / "catalog.sqlite")) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO snapshot VALUES(?)", (snapshot["head"],))
            for key, t in snapshot["tasks"].items():
                db.executemany(
                    "INSERT INTO planned VALUES(?,?,?)",
                    ((key, j["run_id"], encode(j)) for j in t.get("jobs", [])),
                )
                links = []
                for a in t["attempts"]:
                    rel = "attempts/" + a["id"]
                    if "evidence" in a:
                        a["counts"] = index_result(db, root / rel, t, a, studies)
                        a["report"] = rel + "/result/" + report_path(t)
                        label = ", ".join(f"{k} × {n}" for k, n in a["counts"].items())
                        links.append(
                            reporting.link(root, reporting.cell(label or "record"), a["report"])
                        )
                    if "inference" in a:
                        stats = a["inference"]
                        links.append(
                            f"Mean paired difference {stats['mean_difference']}, exact p = {stats['two_sided_p']}"
                        )
                    for gap in a.get("gaps", []):
                        db.execute(
                            "INSERT INTO gaps VALUES(?,?,?)", (a["id"], gap["run"], encode(gap))
                        )
                        links.append(f"gap {gap['first']}–{gap['last']} ({gap['clock']})")
                    if a.get("writer", {}).get("warning"):
                        links.append("storage warning")
                    if "latest_common_step" in a:
                        links.append(f"common checkpoint {a['latest_common_step']}")
                    if a.get("reason"):
                        reason = reporting.cell(a["reason"][:140])
                        links.append(f"{reason} (attempt `{a['id']}`)")
                    db.execute(
                        "INSERT INTO attempts VALUES(?,?,?,?)",
                        (a["id"], key, a["state"], encode(a)),
                    )
                db.execute(
                    "INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",
                    (
                        key,
                        t["campaign"],
                        t["job"],
                        t["experiment"],
                        t["kind"],
                        t["state"],
                        t.get("selected"),
                        encode(t),
                    ),
                )
                if t.get("waiting_for"):
                    links.append("waiting for " + ", ".join(t["waiting_for"]))
                if t.get("block_reason"):
                    links.append(reporting.cell(t["block_reason"]))
                lines.append(
                    f"| {key} | {t['profile']} | {t['state']} | {' · '.join(links) or '—'} |"
                )
        lines.extend(reporting.consolidate(root, snapshot, studies))
        (staging / "summary.json").write_text(json.dumps(snapshot, sort_keys=True, indent=2) + "\n")
        (staging / "summary.md").write_text("\n".join(lines) + "\n")
        (root / "reports").mkdir(exist_ok=True)
        for name in ("catalog.sqlite", "reports/summary.md", "reports/summary.json"):
            source = staging / Path(name).name
            with source.open("rb") as stream:
                os.fsync(stream.fileno())
            source.replace(root / name)
            directory = os.open((root / name).parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
