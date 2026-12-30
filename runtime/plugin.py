"""Project SDK v1. The host owns scheduling, checkpoint envelopes and selection."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .plan import MIB, digest, encode, file_id, integer, name, read, require, unique


def call(t, data, lease=None):
    with tempfile.TemporaryDirectory() as tmp:
        module = Path(tmp) / "engine.py"
        with Path(t["engine"]).open("rb") as stream:
            module.write_bytes(stream.read(MIB + 1))
        require(file_id(module) == t["plugin"]["sha256"], "engine source changed")
        output = Path(tmp) / "output"
        with (Path(tmp) / "log").open("wb") as log:
            p = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    Path(__file__).with_name("plugin_worker.py"),
                    module,
                    output,
                ],
                input=encode(data).encode(),
                cwd=tmp,
                stdout=log,
                stderr=log,
                check=False,
                pass_fds=() if lease is None else (lease,),
                timeout=t["plugin"]["segment_seconds"],
            )
        if p.returncode:
            message = (Path(tmp) / "log").read_bytes()[-512:].decode(errors="replace").strip()
            raise ValueError(f"plugin exit {p.returncode}: {message}")
        reply = json.loads(read(output), object_pairs_hook=unique)
        require(isinstance(reply, dict) and reply.get("valid") is True, "invalid engine reply")
        return reply


def plan(t, path, item, binary, registry):
    from .extensions import bind

    require("engine" not in item, "choose one engine provider")
    if isinstance(item["plugin"], dict):
        return bind(binary, t, registry, item["plugin"])
    descriptor = path.parent / item["plugin"]
    plugin = json.loads(read(descriptor), object_pairs_hook=unique)
    spec, module = python_descriptor(descriptor, plugin)
    if "plugin_lock" in item:
        require(
            item["plugin_lock"] == digest([spec, t["input"]]),
            "optional provider or recipe changed since unpacking",
        )
    return python_plan(t, spec, module)


def validate_python_manifest(plugin):
    events = isinstance(plugin, dict) and plugin.get("api") == "biosphere.events.v1"
    require(
        isinstance(plugin, dict)
        and set(plugin)
        == {
            "api",
            "id",
            "version",
            "module",
            "backend",
            "state_schema",
            *(() if events else ("metric",)),
            "capabilities",
            "state_bytes",
            "host_mib",
            "segment_seconds",
        }
        and plugin["api"] in ("biosphere.engine.v1", "biosphere.events.v1"),
        "unsupported plugin manifest",
    )
    for key in ("id", "version", "state_schema"):
        name(plugin[key])
    if not events:
        name(plugin["metric"])
    require(
        plugin["backend"] == "cpu"
        and plugin["capabilities"]
        == ["checkpoint", "dated_events" if events else "integer_series"],
        "unsupported engine capabilities or placement",
    )
    integer(plugin["state_bytes"], 1, MIB // 2)
    integer(plugin["segment_seconds"], 1, 60)
    integer(plugin["host_mib"], 1)


def python_descriptor(descriptor, plugin):
    validate_python_manifest(plugin)
    module = (descriptor.parent / plugin.pop("module")).resolve(strict=True)
    require(module.is_file() and module.stat().st_size <= MIB, "expected module up to 1 MiB")
    plugin["sha256"] = file_id(module)
    return plugin, module


def python_plan(t, plugin, module):
    plugin = dict(plugin)
    size = plugin["state_bytes"]
    t.update(engine=str(module), plugin=plugin, profile="plugin")
    recipe = json.loads(t["input"], object_pairs_hook=unique)
    require(
        isinstance(recipe, dict)
        and set(recipe) == {"config", "stop", "checkpoint_every"}
        and isinstance(recipe["config"], dict),
        "invalid plugin recipe",
    )
    stop = integer(recipe["stop"], 1, 256)
    period = integer(recipe["checkpoint_every"], 1, stop)
    call(t, {"config": recipe["config"]})
    t["storage"] = {"runs": 1, "projected_bytes": (size + 16384) * (2 + stop // period)}
    if plugin["api"] == "biosphere.events.v1":
        t["profile"] = "events"
        plugin["segment_bytes"] = size + 16384 + 512 * (period + 1)
        t["storage"].update(
            event_limit=4 * (stop + 1),
            projected_bytes=plugin["segment_bytes"] * (2 + stop // period)
            + 2 * (65536 + 768 * (stop + 1)),
        )
    t["study"] = digest([plugin, recipe])
    t["jobs"] = [{"run_id": digest([t["study"], 0])}]
    return plugin["host_mib"]


def publish(path, value):
    staging = path.with_suffix(".tmp")
    with staging.open("w") as stream:
        stream.write(encode(value) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    staging.replace(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def checkpoint(path, run, attempt, step):
    record = json.loads(read(path), object_pairs_hook=unique)
    body = record["body"]
    require(
        digest(body) == record["sha256"]
        and body["run"] == run
        and body["attempt"] == attempt
        and body["step"] == step,
        "invalid plugin checkpoint",
    )
    return body


def rebuild(out):
    reports = out / "reports"
    reports.mkdir(exist_ok=True)
    publish(reports / "summary.json", json.loads((out / "outcome.json").read_bytes()))


def validate_events(blocks, first, last, previous):
    require(isinstance(blocks, list) and len(blocks) == last - first + 1, "missing event interval")
    for block in blocks:
        require(
            isinstance(block, list) and len(block) <= 4 and len(encode(block)) <= 512,
            "event budget exceeded",
        )
        for event in block:
            require(isinstance(event, dict) and set(event) == {"kind", "value"}, "invalid event")
            name(event["kind"])
            integer(event["value"], -(2**63), 2**63 - 1)
    if previous is not None:
        require(
            encode(blocks[0]) == encode(previous["samples"][-1]), "inconsistent restored events"
        )


def run_segment(binary, t, request, previous, native, lease):
    """Return the complete interval payload before publishing a checkpoint."""
    from .extensions import segment

    if t["profile"] in ("composition", "environment"):
        from .composition import interval

        return interval(binary, t, request, previous, native, lease)
    plugin = t["plugin"]
    first, step = request["first"], request["last"]
    if native:
        reply = segment(binary, t, request, lease)
        frames = reply["views"]
        require(
            isinstance(frames, list)
            and len(frames) == step - first + 1
            and all(
                isinstance(f, dict)
                and f["tick"] == first + i
                and isinstance(f["bits"], str)
                and len(f["bits"]) == 256
                and set(f["bits"]) <= {"0", "1"}
                for i, f in enumerate(frames)
            )
            and frames[-1] == reply["state"]
            and (previous is None or previous["state"] == frames[0]),
            "invalid native views",
        )
    elif t["profile"] == "events":
        reply = call(t, dict(request, dated_events=True), lease)
        validate_events(reply["samples"], first, step, previous)
        require(len(encode(reply["state"])) <= plugin["state_bytes"], "oversized event state")
        return {"state": reply["state"], "samples": reply["samples"]}
    else:
        reply = call(t, request, lease)
    low, high = (0, 2**64) if native else (-(2**63), 2**63)
    values = reply["samples"]
    require(
        isinstance(values, list)
        and len(values) == step - first + 1
        and all(type(x) is int and low <= x < high for x in values)
        and len(encode(reply["state"])) <= plugin["state_bytes"],
        "invalid plugin segment",
    )
    if previous is not None:
        require(
            values[0] == previous["samples"][-1],
            "inconsistent restored observation",
        )
    data = {"state": reply["state"], "samples": values}
    if native:
        data["views"] = frames
    return data


def execute(t, folder, source, lease, binary):
    out = folder / "result"
    out.mkdir(exist_ok=True)
    if "factorial" in t:
        from . import factorial

        report = factorial.execute(t, out, lease, binary, folder.name)
    elif "replication" in t:
        from . import replication

        report = replication.execute(t, out, lease, binary, folder.name)
    elif "branch" in t:
        from . import branch

        report = branch.execute(t, out, source, lease, binary, folder.name)
    else:
        report = execute_one(t, out, source, lease, binary, folder.name)
    rebuild(out)
    return int(bool(report["failed"] or "matching_error" in report))


def execute_one(t, out, source, lease, binary, aid):
    out.mkdir(exist_ok=True)
    sealed = out / "outcome.json"
    prior = json.loads(read(sealed)) if sealed.exists() else None
    recipe = json.loads(t["input"])
    plugin = t["plugin"]
    environment = t["profile"] == "environment"
    composed = t["profile"] == "composition"
    native = t["profile"] == "sdk" or (
        composed and plugin["providers"]["engine"]["api"] == "biosphere.c.v1"
    )
    series = {k: [] for k in plugin.get("measurements", {})}
    trace = "exchanges" if environment else "decisions"
    events = []
    initial_ports = None
    initial_spent = {}
    if native:
        recipe = {
            "config": recipe,
            "stop": recipe["steps"],
            "checkpoint_every": plugin["checkpoint_every"],
        }
    views = []
    run = t["jobs"][0]["run_id"]
    stop = recipe["stop"]
    period = recipe["checkpoint_every"]
    start = 0
    previous = None
    restore = None
    if source:
        parent = json.loads(read(source / "outcome.json"))
        choices = [e for e in parent["checkpoints"] if t["step"] in ("latest", e["step"])]
        require(choices, "requested plugin checkpoint unavailable")
        restore = choices[-1]
        start = restore["step"]
        path = source / f"{start}.json"
        require(file_id(path) == restore["manifest_sha256"], "changed plugin source")
        previous = checkpoint(path, restore["run_id"], restore["attempt_id"], start)
        if environment:
            require(digest(previous["state"]) == restore["sha256"], "changed environment snapshot")
    samples = []
    entries = []
    reason = ""
    first = start
    policy = t["writer_policy"]
    for step in (
        [start] + list(range(start + period, stop, period)) + ([stop] if stop > start else [])
    ):
        path = out / f"{step}.json"
        if prior is not None and len(entries) == len(prior["checkpoints"]):
            reason = prior["attempts"][0]["reason"]
            break
        existing = path.exists()
        if not existing:
            require(prior is None, "missing committed plugin checkpoint")
            estimate = plugin.get("segment_bytes", plugin["state_bytes"] + 16384)
            if (
                shutil.disk_usage(out).free < policy["reserve_bytes"] + estimate
                or (len(entries) + 1) * estimate * 100
                >= policy["limit_bytes"] * policy["protect_percent"]
            ):
                reason = "storage_pressure"
                break
            request = {
                "config": recipe["config"],
                "first": first,
                "last": step,
                "state_bytes": plugin["state_bytes"],
            }
            if environment:
                request.update(run_id=run, attempt_id=aid)
            if previous is not None:
                request["state"] = previous["state"]
            try:
                data = run_segment(binary, t, request, previous, native, lease)
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
                reason = str(error)[:768] or "plugin failure"
                break
            body = {
                "run": run,
                "attempt": aid,
                "step": step,
                "first": first,
                "predecessor": digest(previous),
                **data,
            }
            publish(path, {"body": body, "sha256": digest(body)})
        body = checkpoint(path, run, aid, step)
        require(
            body["predecessor"] == digest(previous) and body["first"] == first,
            "disconnected plugin checkpoint",
        )
        if t["profile"] == "events" and existing:
            validate_events(body["samples"], first, step, previous)
        if environment and existing:
            from .environment import verify_interval

            verify_interval(plugin, body, first, step, previous)
        if native:
            views.extend(body["views"][1:] if entries else body["views"])
        if environment and not entries:
            initial_ports = body["state"]["ports"]
            initial_children = body["state"].get("subworlds")
            initial_spent = body["state"].get("spent", {})
        offset = int(bool(entries))
        if composed or environment:
            for alias, values in series.items():
                values.extend(body["series"][alias][offset:])
            events.extend(body[trace])
        else:
            samples.extend(body["samples"][offset:])
        previous = body
        first = step
        entries.append(
            {
                "run_id": run,
                "attempt_id": aid,
                "step": step,
                "sha256": digest(body["state"]),
                "manifest_sha256": file_id(path),
            }
        )
    trajectories = list(series.values()) if composed or environment else [samples]
    require(
        reason or all(len(v) == stop - start + 1 for v in trajectories),
        "incomplete plugin trajectory",
    )
    state = "failed" if reason else "completed"
    attempt = {
        "run_id": run,
        "attempt_id": aid,
        "state": state,
        "selected": not reason,
        "reason": reason,
    }
    if reason:
        attempt["observation_gap"] = {
            "valid": False,
            "first": start,
            "last": stop,
            "clock": "tick",
            "reason": reason,
        }
    report = {
        "campaign_id": t["job"],
        "study_sha256": t["study"],
        "plugin": plugin,
        "runs": [
            {
                "run_id": run,
                "state": state,
                "first": start,
                "last": stop,
            }
        ],
        "attempts": [attempt],
        "checkpoints": entries,
        "completed": int(not reason),
        "failed": int(bool(reason)),
        "pending": 0,
    }
    if t["profile"] == "events":
        report["runs"][0]["events"] = (
            None
            if reason
            else [
                {"tick": tick, "ordinal": ordinal, **event}
                for tick, block in enumerate(samples, start)
                for ordinal, event in enumerate(block)
            ]
        )
    elif composed or environment:
        report["measurements"] = plugin["measurements"]
        report["runs"][0]["series"] = None if reason else series
        report["runs"][0][trace] = None if reason else events
    else:
        report["runs"][0]["samples"] = None if reason else samples
        report["measurement"] = (
            plugin["measurement"] if native else {"name": plugin["metric"], "type": "int64"}
        )
    if native:
        report["runs"][0]["views"] = None if reason else views
    if environment and not reason:
        from .exchange import inventory

        if "inheritance" in plugin.get("mixed", {}):
            report["runs"][0]["rule_registry"] = previous["state"]["mixed"]["registry"]
        starting = inventory(plugin["ports"], initial_ports)
        ending = inventory(plugin["ports"], previous["state"]["ports"])
        if "subworlds" in plugin:
            from .subworlds import include
            from .subworlds import reconcile as audit_children

            include(plugin, starting, initial_children)
            include(plugin, ending, previous["state"]["subworlds"])
            report["runs"][0]["subworlds"] = {
                "audit": audit_children(initial_children, previous["state"]["subworlds"], events),
                "start": initial_children,
                "end": previous["state"]["subworlds"],
            }
        if "flows" in plugin:
            from .flows import reconcile

            report["runs"][0]["balance"] = reconcile(plugin, starting, ending, events)
            report["runs"][0]["budgets"] = {
                key: {
                    "limit": flow["budget"],
                    "start": initial_spent[key],
                    "end": previous["state"]["spent"][key],
                }
                for key, flow in plugin["flows"].items()
            }
        else:
            require(starting == ending, "environment inventory changed")
        report["runs"][0].update(
            initial_ports=initial_ports, inventory={"start": starting, "end": ending}
        )
    if restore:
        report["restore"] = restore
    if prior is not None:
        require(digest(prior) == digest(report), "plugin outcome mismatch")
    else:
        publish(sealed, report)
    return report
