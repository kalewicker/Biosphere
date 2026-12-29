"""Attempt-scoped safe point controls. Only the worker publishes acknowledgments."""

import hashlib
import json
import os
import re
import tempfile
import uuid
from pathlib import Path

from .frames import MAX_BYTES, decode, frame_path
from .plan import MIB, require


def location(entry, row):
    root = Path(entry["path"]).resolve()
    worker = row["worker"]
    require(re.fullmatch("[0-9a-f]{64}", worker), "Invalid worker ID")
    attempt = frame_path(root, row, 0).parents[1]
    folder = root / "attempts" / row["attempt"] / "controls" / worker
    require(folder.resolve() == folder and attempt.resolve() == attempt, "Unexpected control link")
    return folder, attempt


def load(path):
    require(not path.is_symlink() and path.stat().st_size <= 4096, "Invalid control record")
    return json.loads(path.read_bytes())


def status(entry, row):
    if row["sealed"] or row["profile"] not in ("life", "field", "hypergraph"):
        return None
    folder, attempt = location(entry, row)
    path = folder / "status.json"
    if not path.exists() or (attempt / "outcome.json").exists():
        return None
    view = load(path)
    target = {k: row[k] for k in ("attempt", "task", "run", "worker")}
    target["project"] = entry["id"]
    if "branch" in view["target"]:
        target["branch"] = row["treatment"]
    require(view["target"] == target, "Control identity changed")
    revision = view["revision"]
    require(type(revision) is int and 0 <= revision <= 512, "Invalid revision")
    request = folder / f"{revision}.json"
    if request.exists():
        view["pending"] = load(request)
    return view


def send(entry, row, expected, action, request_id=None):
    folder, _ = location(entry, row)
    view = status(entry, row)
    require(
        view and expected and view["target"] == expected["target"], "Worker no longer available"
    )
    revision = expected["revision"]
    request = {
        "target": view["target"],
        "id": request_id or uuid.uuid4().hex,
        "revision": revision,
        "requested": expected["tick"],
        "action": action,
    }
    require(re.fullmatch("[a-f0-9]{32}", request["id"]), "Invalid command ID")
    require(type(revision) is int and 0 <= revision < 512, "Invalid control revision")
    path = folder / f"{revision}.json"
    if path.exists() and load(path) == request:
        return request
    require(
        view["revision"] == revision and "pending" not in view, "Stale or pending control request"
    )
    require(
        type(expected["tick"]) is int and 0 <= expected["tick"] <= view["tick"], "Invalid boundary"
    )
    allowed = {
        "paused": {"resume", "step", "pace"},
        "paced": {"pause", "resume"},
        "running": {"pause"},
    }
    require(action in allowed.get(view["state"], set()), "Command unavailable at this boundary")
    require(revision < 511 or action == "resume", "Control limit reached. Resume to finish")
    if request_id:
        require(
            all(load(folder / f"{i}.json")["id"] != request_id for i in range(revision)),
            "Command ID already used at another boundary",
        )
    with tempfile.NamedTemporaryFile(dir=folder) as stream:
        stream.write(json.dumps(request).encode())
        stream.flush()
        os.fsync(stream.fileno())
        # A second client cannot replace the winner of this revision.
        os.link(stream.name, path)
    return request


def preview(entry, row, view):
    folder, _ = location(entry, row)
    path = folder / "preview"
    require(not path.is_symlink(), "Invalid preview path")
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if hashlib.sha256(raw).hexdigest() != view["sha256"]:
        return None  # Worker advanced during the read. Poll again.
    return decode(row["profile"], raw, view["tick"], row["seed"])


def query(project, args):
    """Rebuild routing from the project's worker roster, never from request paths."""
    from .studio import Library, snapshot

    entry = snapshot(project.root)
    with tempfile.TemporaryDirectory() as tmp:
        rows = Library(tmp, project.binary).streams(entry)
    result = []
    checked = set()
    for row in rows:
        if row["profile"] not in ("life", "field", "hypergraph"):
            continue
        if args.worker and row["worker"] != args.worker:
            continue
        view = status(entry, row)
        if args.command:
            require(
                args.worker and args.revision is not None and args.tick is not None,
                "Specify worker, expected revision and tick",
            )
            require(view, "No active control channel")
            expected = dict(view, revision=args.revision, tick=args.tick)
            return send(entry, row, expected, args.command, args.request_id)
        if view:
            result.append(view)
        elif row["sealed"]:
            _, attempt = location(entry, row)
            path = attempt / "controls.json"
            if path.is_file():
                require(not path.is_symlink() and path.stat().st_size <= MIB, "Invalid receipt")
                if row["task"] not in checked:
                    project.inspect(row["task"])
                    checked.add(row["task"])
                receipt = json.loads(path.read_bytes())
                require(receipt["target"]["worker"] == row["worker"], "Wrong receipt identity")
                result.append(dict(receipt, state="sealed"))
    require(not args.command, "Unknown worker")
    return result
