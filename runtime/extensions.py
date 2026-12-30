"""Explicit, project-local provider registry and C ABI segment transport."""

import json
import subprocess
import tempfile
from pathlib import Path

from .plan import digest, encode, file_id, integer, name, read, require, unique


def invoke(binary, *args, lease=None):
    p = subprocess.run(
        [binary / "biosphere", "sdk", *args],
        capture_output=True,
        check=False,
        timeout=10,
        pass_fds=() if lease is None else (lease,),
    )
    require(
        p.returncode == 0,
        p.stderr[-512:].decode(errors="replace").strip() or f"native SDK exit {p.returncode}",
    )
    result = json.loads(p.stdout, object_pairs_hook=unique)
    require(isinstance(result, dict), "invalid native reply")
    return result


def discover(binary, paths):
    from .plugin import python_descriptor

    require(isinstance(paths, list) and len(paths) <= 64, "expected at most 64 extension paths")
    registry = {}
    for path in paths:
        path = Path(path).resolve(strict=True)
        manifest = path / "manifest.json" if path.is_dir() else path
        data = json.loads(read(manifest), object_pairs_hook=unique)
        require(isinstance(data, dict), "invalid extension")
        if data.get("api") == "biosphere.process.v1":
            from .process_ports import descriptor

            info, spec, module = descriptor(manifest, data)
        elif data.get("api") == "biosphere.coupler.v1":
            from .environment import descriptor

            info, spec, module = descriptor(manifest, data)
        elif data.get("api") == "biosphere.learner.v1":
            from .learner import descriptor

            info, spec, module = descriptor(manifest, data)
        elif data.get("api") == "biosphere.role.v1":
            from .composition import descriptor

            info, spec, module = descriptor(manifest, data)
        elif data.get("api") in ("biosphere.engine.v1", "biosphere.events.v1"):
            spec, module = python_descriptor(manifest, data)
            info = {
                "api": spec["api"],
                "kind": "engine",
                "id": spec["id"],
                "version": spec["version"],
                "operation": spec["id"],
                "state_schema": spec["state_schema"],
                "backend": spec["backend"],
                "capabilities": spec["capabilities"],
                "sha256": spec["sha256"],
            }
            if spec["api"] == "biosphere.events.v1":
                info["view"] = "timeline"
            else:
                info["measurement"] = {"name": spec["metric"], "type": "int64"}
        else:
            require(
                manifest.name == "manifest.json" and data.get("target") == "cpu",
                "expected native CPU manifest",
            )
            module = manifest.parent
            spec = invoke(binary, "describe", module)
            require(
                spec == dict(data, binary_sha256=file_id(module / "plugin.so")),
                "native descriptor changed",
            )
            engine = spec["kind"] == "engine"
            capabilities = ["state_view"] if engine else ["integer_series"]
            if engine and spec["abi_minor"] >= 2:
                capabilities.append("checked_read")
            if spec["checkpoint"]:
                capabilities.append("checkpoint")
            info = {
                "api": "biosphere.c.v1",
                "kind": spec["kind"],
                "id": name(spec["id"]),
                "version": name(spec["version"]),
                "operation": name(spec["operation"]),
                "state_schema": spec["state_schema"],
                "backend": spec["target"],
                "capabilities": capabilities,
                "sha256": spec["binary_sha256"],
            }
            if not engine:
                info["measurement"] = {"name": spec["operation"], "type": "uint64"}
        if "measurement" in info:
            info["measurement_type"] = info["measurement"]["type"]
        key = info["id"]
        require(key not in registry, "duplicate provider ID: " + key)
        registry[key] = (info, spec, str(module))
    return registry


def resolve(registry, kind, query, required=(), *, apis=None):
    require(
        isinstance(query, dict)
        and set(query)
        <= {
            "id",
            "api",
            "operation",
            "version",
            "state_schema",
            "backend",
            "capabilities",
            "measurement_type",
        },
        "invalid provider query",
    )
    caps = query.get("capabilities", [])
    require(
        isinstance(caps, list) and all(isinstance(c, str) for c in caps), "invalid capabilities"
    )
    matches = []
    for entry in registry.values():
        info = entry[0]
        if (
            info["kind"] == kind
            and (apis is None or info["api"] in apis)
            and set(required).union(caps) <= set(info["capabilities"])
            and all(k in info and info[k] == v for k, v in query.items() if k != "capabilities")
        ):
            matches.append(entry)
    require(matches, "no compatible " + kind)
    require(len(matches) == 1, "ambiguous " + kind + " provider")
    return matches[0]


def bind(binary, t, registry, selector):
    from .plugin import python_plan

    if "environment" in selector:
        from .environment import plan

        return plan(binary, t, registry, selector)
    if "observers" in selector:
        from .composition import plan

        return plan(binary, t, registry, selector)
    require(
        set(selector) in ({"engine"}, {"engine", "observer", "checkpoint_every"}),
        "expected an engine or a native engine/observer pair with checkpoint_every",
    )
    native = "observer" in selector
    info, spec, module = resolve(
        registry,
        "engine",
        selector["engine"],
        ["checkpoint", "state_view"] if native else ["checkpoint"],
        apis=None if native else ("biosphere.engine.v1", "biosphere.events.v1"),
    )
    if not native:
        return python_plan(t, spec, module)
    # The original single-observer path requires a native ABI provider.
    libraries = {k: v for k, v in registry.items() if v[0]["api"] == "biosphere.c.v1"}
    observer, obs, library = resolve(
        libraries, "observer", selector["observer"], ["integer_series"]
    )
    require(
        info["state_schema"] == observer["state_schema"] and info["backend"] == observer["backend"],
        "incompatible observer",
    )
    config = json.loads(t["input"], object_pairs_hook=unique)
    require(isinstance(config, dict) and len(encode(config)) <= 16384, "invalid native rule")
    stop = integer(config["steps"], 1, 24)
    period = integer(selector["checkpoint_every"], 1, stop)
    t["engine"] = {"engine": module, "observer": library}
    t["profile"] = "sdk"
    t["plugin"] = {
        "api": info["api"],
        "engine": spec,
        "observer": obs,
        "measurement": observer["measurement"],
        "state_schema": info["state_schema"],
        "checkpoint_every": period,
        "state_bytes": 512,
    }
    require(segment(binary, t, {"config": config}).get("valid") is True, "invalid native config")
    t["study"] = digest([t["plugin"], config])
    t["jobs"] = [{"run_id": digest([t["study"], 0])}]
    t["storage"] = {"runs": 1, "projected_bytes": (512 + 16384) * (2 + stop // period)}
    return 64


def segment(binary, t, request, lease=None):
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "request.json"
        data.write_text(
            encode(dict(request, engine=t["plugin"]["engine"], observer=t["plugin"]["observer"]))
        )
        return invoke(
            binary, "segment", t["engine"]["engine"], t["engine"]["observer"], data, lease=lease
        )
