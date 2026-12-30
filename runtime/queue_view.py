"""Stable task and live-worker identities for Studio's queue."""

from pathlib import Path

from . import controls, lifecycle
from .adapters import checked
from .plan import require
from .project import State
from .studio import ERRORS, reader


def values(jobs, field):
    return ", ".join(sorted({str(j[field]) for j in jobs if field in j}))


def snapshot(library, entry, workers=False, timeline=None):
    root = Path(entry["path"])
    with reader(root / "journal.sqlite") as db:
        state = State(db, root)
        identity = lifecycle.read(db)
        require(identity and identity["id"] == entry["id"], "Project identity changed")
        if entry["head"]:
            require(
                db.execute("SELECT 1 FROM events WHERE checksum=?", (entry["head"],)).fetchone(),
                "Project history changed",
            )
        tasks = state.status()["tasks"] if state.tip else {}
        records = []
        for key, t in tasks.items():
            jobs = state.tasks[key].get("jobs", [])
            retry_block = ""
            if t["state"] == "failed":
                attempt = t["attempts"][-1]["id"]
                if (root / "attempts" / attempt / "result/study.lock.json").exists():
                    retry_block = "Study owns scientific retries"
                elif len(t["attempts"]) >= t["max_attempts"]:
                    retry_block = "Attempt budget exhausted"
            record = {
                "retry_block": retry_block,
                "id": t["job"],
                "task": key,
                "target": state.target(key),
                "state": t["state"],
                "profile": t["profile"],
                "backend": t["backend"],
                "seed": values(jobs, "seed"),
                "treatment": values(jobs, "treatment"),
                "host": t["host_mib"],
                "device": t["device_mib"],
                "disk": t["disk_mib"],
                "attempts": len(t["attempts"]),
                "limit": t["max_attempts"],
                "history": t["attempts"],
                "waiting": t.get("waiting_for", []),
                "block_reason": t.get("block_reason"),
            }
            if (
                not workers
                and timeline == record["id"]
                and t["profile"] == "events"
                and t["state"] == "completed"
            ):
                attempt = t["attempts"][-1]
                report = checked(root / "attempts" / attempt["id"] / "result", t, attempt)
                record["timeline"] = report["runs"][0]
            records.append(record)
    if workers:
        lookup = {r["task"]: r for r in records}
        records = []
        view = library.refresh(entry)
        for row in library.streams(view, active_only=True):
            control = controls.status(entry, row)
            if not control:
                continue
            task = lookup.get(row["task"])
            require(task and task["target"]["attempt"] == row["attempt"], "Worker roster changed")
            records.append(
                dict(
                    task,
                    id=row["stream"],
                    target=control,
                    row=row,
                    state="pending" if "pending" in control else control["state"],
                    seed=str(row["seed"]),
                    treatment=str(row["treatment"]),
                )
            )
    return {
        "rows": records,
        "limits": getattr(state, "limits", {}),
        "archived": identity["archived"],
        "paused": state.paused,
        "head": state.tip,
    }


def actions(rows, workers):
    if not rows:
        return set()
    states = {r["state"] for r in rows}
    if workers:
        result = set()
        if states <= {"running", "paced"}:
            result.add("pause")
        if states <= {"paused", "paced"}:
            result.add("resume")
        return result
    if any(
        r["state"] == "blocked" and r["history"] and r["history"][-1]["state"] == "running"
        for r in rows
    ):
        return set()
    if states == {"failed"} and all(not r["retry_block"] for r in rows):
        return {"retry"}
    if states <= {"queued", "blocked", "held"}:
        result = {"cancel"}
        if states == {"held"}:
            result.add("release")
        elif "held" not in states:
            result.add("hold")
        return result
    return set()


def issue(library, entry, action, rows, workers):
    require(action in actions(rows, workers), "Selection is ineligible for this action")
    if not workers:
        library.project(entry).control_batch(entry["id"], action, [r["target"] for r in rows])
        return f"{action.title()} committed for {len(rows)} tasks"
    require(not library.refresh(entry)["archived"], "Project archived")
    # Worker mailboxes are independent. Report races per worker, never retry by position.
    receipts = []
    for r in rows:
        worker = r["row"]["worker"][:10]
        try:
            request = controls.send(entry, r["row"], r["target"], action)
            receipts.append(
                f"{worker} · {action} requested at {request['requested']} · {request['id'][:10]}"
            )
        except ERRORS as exc:
            receipts.append(f"{worker} · {exc}")
    return "\n".join(receipts)
