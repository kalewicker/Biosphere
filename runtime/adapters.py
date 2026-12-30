"""Translate workflows into commands and bind their published evidence."""

import json
import os
import subprocess
import sys

from .plan import (
    MODULES,
    NATIVE,
    ROOT,
    digest,
    executable,
    file_id,
    implementation,
    override_args,
    require,
)


class PublicationDeferred(ValueError):
    """The native journal is ready for reconciliation under the same attempt."""


def read_json(path):
    return json.loads(path.read_bytes())


def evidence(root, native):
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        require(not path.is_symlink(), "unexpected link in output")
        if not path.is_file() or path.name.endswith(("-shm", "-wal", "-journal")):
            continue
        if native and (rel.parts[0] == "reports" or rel.as_posix() == "catalog.sqlite"):
            continue
        files[str(rel)] = file_id(path)
    return files


def report_path(t):
    return "reports/summary.json" if t["kind"] in NATIVE else "report.json"


def checked(root, t, attempt):
    require(
        digest(evidence(root, t["kind"] in NATIVE)) == attempt["evidence"],
        "changed evidence for " + t["key"],
    )
    report = root / report_path(t)
    require(file_id(report) == attempt["report_sha256"], "changed report for " + t["key"])
    return read_json(report)


def execute(binary, t, folder, source, lease, recover, interactive=None):
    folder.mkdir(parents=True, exist_ok=recover)
    out = folder / "result"
    kind = t["kind"]
    cli = binary / "biosphere"
    data = folder / "input"
    if "input" in t:
        data.write_text(t["input"])
    require(
        implementation(binary, t) == t["implementation"], "implementation changed since submission"
    )

    env = os.environ.copy()
    env.pop("BIOSPHERE_INTERACTIVE", None)
    if interactive and t.get("profile") in ("life", "field", "hypergraph") and kind in NATIVE:
        directory = folder / "controls"
        directory.mkdir(mode=0o700)
        env["BIOSPHERE_INTERACTIVE"] = json.dumps(
            {
                "directory": str(directory),
                "target": {"project": interactive, "attempt": folder.name, "task": t["key"]},
            }
        )
    env.pop("BIOSPHERE_WRITER_POLICY", None)
    if "writer_policy" in t:
        env["BIOSPHERE_WRITER_POLICY"] = json.dumps(t["writer_policy"])

    def invoke(*args):
        with (
            (folder / "stdout.log").open("ab") as stdout,
            (folder / "stderr.log").open("ab") as stderr,
        ):
            return subprocess.run(
                args,
                check=False,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                pass_fds=(lease,),
                start_new_session=True,
            ).returncode

    if "plugin" in t:
        from . import plugin

        code = plugin.execute(t, folder, source, lease, binary)
    elif kind in NATIVE:
        env["BIOSPHERE_PROJECT_ADAPTER"] = "1"
        engine = ["--engine", executable(binary, t["engine"])] if "engine" in t else []
        if recover:
            require((out / "study.lock.json").is_file(), "interrupted before study lock")
            code = invoke(cli, "resume", out, *engine)
        elif kind == "study":
            pin = ["--placement-lock", json.dumps(t["placement"])] if "placement" in t else []
            code = invoke(
                cli, "run", data, out, *engine, *pin, *override_args(t.get("overrides", {}))
            )
        elif kind == "fork":
            code = invoke(cli, "fork", source, data, out)
        else:
            extra = ["--edge-cap", str(t["edge_cap"])] if "edge_cap" in t else []
            if "patch" in t:
                extra = ["--patch", json.dumps(t["patch"])]
            code = invoke(cli, "restore", source, str(t["step"]), out, *engine, *extra)
        if code == 76:
            raise PublicationDeferred(
                f"Publication interrupted for {t['key']}. See {folder / 'stderr.log'}. "
                "Resolve the storage error and use biosphere project resume."
            )
    else:
        module = MODULES[kind][0]
        cmd = [sys.executable, "-I", "-B", ROOT / "runtime/entry.py", "--module", module]
        extra = ["--bin", binary] if kind in ("specimens", "neural", "discovery") else []
        design_args = ["--design", data] if "discovery_budget" in t else []
        extra.extend(design_args)
        if kind == "distributed":
            extra = [binary]
        code = 0
        if kind in ("resource_panel", "learner", "symbolic", "mesh"):
            code = invoke(*cmd, "resume" if recover else "run", out, data)
        elif not recover or kind == "discovery":
            if kind in ("observe", "evaluate"):
                code = invoke(*cmd, kind, source or data, out)
            else:
                code = invoke(*cmd, "resume" if recover else "run", out, *extra)
        if code == 0 or (kind == "discovery" and code == 1):
            verify_args = {
                "discovery": design_args,
                "distributed": [binary],
                "resource_panel": [data],
                "symbolic": [data],
                "learner": [data],
                "mesh": [data],
            }.get(kind, [])
            verified = invoke(*cmd, "verify", out, *verify_args)
            if kind == "discovery" and verified == 1 and code == 1:
                pass  # The independent verifier reproduced the incomplete denominator.
            elif verified:
                code = 2
    report = out / report_path(t)
    result = {"state": "completed", "exit_code": code}
    if code and "plugin" not in t:
        log = folder / "stderr.log"
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 512))
            reason = stream.read().decode(errors="replace").strip()
        result.update(state="failed", reason=reason or f"workflow exit {code}")
    if report.is_file() and (not code or (code == 1 and (kind in NATIVE or kind == "discovery"))):
        info = read_json(report)
        if kind == "mesh" and info["failure"]:
            result.update(
                state="stopped",
                reason=f"mesh projection rejected at tick {info['failure']['tick']}",
            )
        if kind == "symbolic" and not info["normal"]:
            result.update(state="stopped", reason="symbolic limit: " + info["reason"])
        if kind in NATIVE:
            require(
                info["study_sha256"] == t.get("study", info["study_sha256"]),
                "study identity mismatch",
            )
            if "worker_bound_ms" in t:
                result["usage_ms"] = {
                    a["attempt_id"]: a.get("elapsed_ms") for a in info["attempts"]
                }
            writers = [a["writer"] for a in info["attempts"] if "writer" in a]
            if writers:
                result["writer"] = {
                    "payload_bytes": sum(w["payload_bytes"] for w in writers),
                    "peak_pending_bytes": max(w["peak_pending_bytes"] for w in writers),
                    "backpressure_waits": sum(w["backpressure_waits"] for w in writers),
                    "warning": any(w["warning"] for w in writers),
                }
            result["gaps"] = [
                dict(a["observation_gap"], run=a["run_id"])
                for a in info["attempts"]
                if "observation_gap" in a
            ]
            if info.get("checkpoints"):
                steps = {r["run_id"]: set() for r in info["runs"]}
                for entry in info["checkpoints"]:
                    steps[entry["run_id"]].add(entry.get("step", entry.get("batch")))
                common = set.intersection(*steps.values())
                if common:
                    result["latest_common_step"] = max(common)
            if info.get("stopped") and not info["failed"] and not info["pending"]:
                result.update(
                    state="stopped",
                    reason="paused" if t["profile"] == "external" else "resource stop",
                )
            elif "matching_error" in info:
                result.update(state="failed", reason=info["matching_error"])
            elif code:
                reasons = sorted({a["reason"] for a in info["attempts"] if a["state"] == "failed"})
                result.update(
                    state="failed",
                    reason=", ".join(reasons) or "incomplete study, see run attempts",
                )
        result.update(report_sha256=file_id(report), evidence=digest(evidence(out, kind in NATIVE)))
    elif not code:
        raise ValueError("missing workflow report")
    return result
