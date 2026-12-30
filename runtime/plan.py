"""Compile a closed set of workflow adapters into immutable local submissions."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIB = 1 << 20
ASSEMBLER_ASSETS = [
    "engines/assembler/world.py",
    "science/measurements/construction.py",
    "science/measurements/__init__.py",
    "science/measurements/histograms.py",
    "science/measurements/regimes.py",
]
MODULES = {
    "learner": ("runtime.learner", [], []),
    "mesh": ("runtime.mesh", [], ["engines/mesh/solver.py"]),
    "symbolic": ("runtime.symbolic", [], ["engines/symbolic/reducer.py"]),
    "chemistry": ("runtime.chemistry", [], [*ASSEMBLER_ASSETS, "engines/chemistry/world.py"]),
    "autopsy": ("runtime.autopsy_panel", [], ASSEMBLER_ASSETS),
    "combination": (
        "runtime.combination_panel",
        [],
        [*ASSEMBLER_ASSETS, "engines/assembler/ports.py"],
    ),
    "observe": ("science.measurements", [], []),
    "evaluate": ("science.measurements", [], []),
    "discovery": (
        "discovery.e07",
        ["rules"],
        ["examples/discovery-e07.json", "protocols/discovery-e07.md"],
    ),
    "resource_panel": (
        "engines.coupled.panel",
        [],
        [
            "examples/coupled-e08.json",
            "engines/coupled/world.py",
            "engines/coupled/ledger.py",
            "engines/coupled/study.py",
            "engines/coupled/panel.py",
        ],
    ),
    "coupled": ("engines.coupled", [], ["examples/coupled-e08.json"]),
    "neural": ("engines.neural", ["neural"], ["examples/neural-e09.json"]),
    "specimens": ("science.specimens", ["rules", "field"], ["examples/specimens-e10.json"]),
    "distributed": (
        "runtime.local_queue",
        ["life"],
        ["examples/distributed-e11.json", "tests/fixtures/expected.json"],
    ),
}
FIELDS = {
    "learner": {"input", "provider"},
    "mesh": {"input"},
    "symbolic": {"input"},
    "study": {"recipe", "engine", "plugin", "plugin_lock", "overrides"},
    "factorial": {"recipe", "plugin", "plan", "forecast"},
    "replicate": {"recipe", "plugin", "plan", "forecast"},
    "fork": {"source", "plan"},
    "restore": {"source", "step", "edge_cap", "patch"},
    "observe": {"source"},
    "evaluate": {"input"},
    "discovery": {"design"},
    "resource_panel": {"design"},
}
NATIVE = {"study", "fork", "restore", "replicate", "factorial"}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def file_id(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(MIB), b""):
            h.update(block)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, low=1, high=2**31 - 1):
    require(
        type(value) is int and low <= value <= high, f"expected integer between {low} and {high}"
    )
    return value


def name(value):
    require(
        isinstance(value, str) and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value),
        "invalid name",
    )
    return value


def read(path):
    require(
        path.is_file() and path.stat().st_size <= 4 * MIB,
        "missing or oversized input: " + str(path),
    )
    return path.read_text(encoding="utf-8")


def executable(binary, engine):
    if engine != "seed-square":
        return Path(engine)
    path = binary / engine
    return path if path.exists() else binary.parent / "libexec/biosphere" / engine


def implementation(binary, t):
    paths = {"biosphere": binary / "biosphere"}
    if t["kind"] in NATIVE:
        if t["profile"] in ("composition", "environment"):
            if t["profile"] == "environment":
                paths["ledger"] = ROOT / "engines/coupled/ledger.py"
            for key, location in t["engine"].items():
                spec = t["plugin"]["providers"][key]
                module = Path(location)
                if spec["api"] == "biosphere.c.v1":
                    paths[key + "/manifest"] = module / "manifest.json"
                    module = module / "plugin.so"
                require(file_id(module) == spec["sha256"], "composition provider changed: " + key)
                paths["provider/" + key] = module
        elif t["profile"] == "sdk":
            for kind, folder in t["engine"].items():
                paths[kind] = Path(folder) / "plugin.so"
                paths[kind + "_manifest"] = Path(folder) / "manifest.json"
                require(
                    file_id(paths[kind]) == t["plugin"][kind]["binary_sha256"],
                    "native provider changed",
                )
        elif "plugin" in t:
            paths["engine"] = Path(t["engine"])
        elif t["profile"] == "external":
            paths["engine"] = executable(binary, t["engine"])
        else:
            suffix = "" if t["backend"] == "cpu" else "-" + t["backend"]
            paths["worker"] = binary / ("biosphere-" + t["profile"] + suffix)
    else:
        module, workers, assets = MODULES[t["kind"]]
        folder = {"discovery": "discovery", "distributed": "distributed"}.get(
            t["kind"], module.replace(".", "/")
        )
        paths.update({w: binary / ("biosphere-" + w) for w in workers})
        paths.update({a: ROOT / a for a in assets})
        paths.update({str(p.relative_to(ROOT)): p for p in (ROOT / folder).rglob("*.py")})
    paths.update({str(p.relative_to(ROOT)): p for p in (ROOT / "runtime").glob("*.py")})
    return digest([sys.version, {k: file_id(p) for k, p in paths.items()}])


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate JSON key")
    return dict(pairs)


def default_disk(projected, minimum=16):
    """Reserve coordinator metadata and size writers for 85% use."""
    return max(minimum, 2 + (100 * projected + 85 * MIB - 1) // (85 * MIB))


def override_args(values):
    require(
        isinstance(values, dict)
        and len(values) <= 128
        and len(
            json.dumps(values, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        )
        <= 65536,
        "expected an override map within 64 KiB",
    )
    args = []
    for pointer, value in values.items():
        require(
            isinstance(pointer, str) and "=" not in pointer and "\0" not in pointer,
            "invalid override pointer",
        )
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        args.extend(["--set", pointer + "=" + payload])
    return args


def public_plan(plan):
    """Keep the captured input and resolved executable private to the submission."""
    return {
        **plan,
        "tasks": [
            {k: v for k, v in task.items() if k not in ("input", "engine")}
            for task in plan["tasks"]
        ],
    }


def compile_plan(path, binary, existing=None):
    path = Path(path).resolve()
    doc = json.loads(read(path), object_pairs_hook=unique)
    return compile_document(path, binary, doc, existing)


def compile_document(path, binary, doc, existing=None, *, search_budget=False):
    design = None
    if isinstance(doc, dict) and "design" in doc:
        from .design import expand

        require(
            set(doc) == {"version", "name", "limits", "design"}, "design replaces the task list"
        )
        doc = dict(doc)
        design = doc.pop("design")
        doc["tasks"] = expand(design)
        # All proposals must be compiled against the same authored study.
        captured = read(path.parent / design["recipe"])
        seen = {}

    require(
        isinstance(doc, dict)
        and set(doc) - {"extensions"} == {"version", "name", "limits", "tasks"}
        and integer(doc["version"]) == 1,
        "expected project manifest v1",
    )
    batch = name(doc["name"])
    limits = doc["limits"]
    require(
        isinstance(limits, dict)
        and set(limits) - {"warn_percent", "protect_percent", "reserve_mib"}
        == {"slots", "host_mib", "device_mib", "disk_mib"},
        "invalid resource limits",
    )
    warn = integer(limits.get("warn_percent", 70), 1, 99)
    protect = integer(limits.get("protect_percent", 85), warn + 1, 100)
    reserve = integer(limits.get("reserve_mib", 4), 0)
    integer(limits["slots"], 1, 64)
    for k in ("host_mib", "device_mib", "disk_mib"):
        integer(limits[k], int(k != "device_mib"))
    tasks = {}
    require(
        isinstance(doc["tasks"], list) and 0 < len(doc["tasks"]) <= 1024, "expected 1 to 1024 tasks"
    )
    from .extensions import discover

    locations = doc.get("extensions", [])
    require(isinstance(locations, list), "invalid extensions")
    registry = discover(binary, [path.parent / loc for loc in locations])
    total = 0
    for item in doc["tasks"]:
        key = name(item["id"])
        kind = item["kind"]
        require(
            key not in tasks and (kind in MODULES or kind in NATIVE),
            "duplicate task or unknown workflow",
        )
        require(
            set(item)
            <= (
                {"id", "kind", "priority", "after", "host_mib", "disk_mib", "max_attempts"}
                | FIELDS.get(kind, set())
            ),
            "unexpected task field",
        )

        require(
            "plugin_lock" not in item or isinstance(item.get("plugin"), str),
            "plugin lock requires a Python provider path",
        )

        def ref(s):
            if isinstance(s, str) and "/" in s:
                require(
                    existing and s in existing and not s.startswith(batch + "/"),
                    "unknown project source",
                )
                return s
            require(name(s) in tasks, "dependencies must precede task")
            return batch + "/" + s

        after = item.get("after", [])
        require(isinstance(after, list), "invalid dependencies")
        t = {
            "key": batch + "/" + key,
            "kind": kind,
            "after": [ref(s) for s in after],
            "profile": kind,
            "backend": "cpu",
            "priority": integer(item.get("priority", 0), -1000, 1000),
            "max_attempts": integer(item.get("max_attempts", 1), 1, 8),
        }
        host, device, disk = 128, 0, 16
        identity = [kind]
        if kind in ("replicate", "factorial"):
            from . import factorial, replication

            planner = factorial if kind == "factorial" else replication

            t["input"] = read(path.parent / item["recipe"])
            data = read(path.parent / item["plan"])
            total += len(data.encode())
            host = planner.plan(
                binary, t, registry, item["plugin"], json.loads(data, object_pairs_hook=unique)
            )
            identity.append(t["study"])
        elif kind == "study" and "plugin" in item:
            require("overrides" not in item, "plugin recipes do not accept study overrides")
            from . import plugin

            t["input"] = read(path.parent / item["recipe"])
            host = plugin.plan(t, path, item, binary, registry)
            identity.append(t["study"])
        elif kind == "study":
            source = path.parent / item["recipe"]
            t["input"] = captured if design is not None else read(source)
            args = override_args(item.get("overrides", {}))
            if args:
                t["overrides"] = item["overrides"]
            previous = (existing or {}).get(t["key"], {})
            if previous.get("placement") and previous.get("input") == t["input"]:
                args = [*args, "--placement-lock", json.dumps(previous["placement"])]
            # Compile the captured bytes, even if the original is concurrently edited.
            with tempfile.TemporaryDirectory() as tmp:
                frozen = Path(tmp) / "study.yaml"
                frozen.write_text(t["input"])
                result = subprocess.run(
                    [binary / "biosphere", "plan", frozen, "--dry-run", *args],
                    capture_output=True,
                    check=False,
                    timeout=130,
                )
                require(result.returncode == 0, result.stderr.decode(errors="replace")[:1024])
                plan = json.loads(result.stdout)
            t["profile"] = plan["profile"]
            if "clock" in plan:
                t["clock"] = plan["clock"]
            t["study"] = plan["study_sha256"]
            t["jobs"] = plan["jobs"]
            if plan["profile"] == "hypergraph":
                params = plan["recipe"]["model"]["parameters"]
                if params["rule"] == "double_live":
                    t["cap"] = params["edge_cap"]
            identity.append(t["study"])
            execution = plan["recipe"]["execution"]
            t["backend"] = execution["backend"]
            if "placement" in plan:
                t["placement"] = plan["placement"]
                t["backend"] = t["placement"]["backend"]
            budget = execution["budget_per_run"]
            if search_budget:
                t["worker_bound_ms"] = (
                    1000
                    * len(t["jobs"])
                    * execution.get("max_attempts", 1)
                    * budget["wall_seconds"]
                )
            host = budget.get("host_mib", host)
            if t["backend"] != "cpu":
                device = budget["device_mib"]
            if "storage" in plan:
                t["storage"] = dict(plan["storage"], runs=len(plan["jobs"]))

            if t["profile"] == "external":
                level = plan["recipe"]["model"].get("adapter_level", 1)
                if level >= 2:
                    t["adapter_level"] = level
                    # One bounded journal per engine attempt, plus one atomic replacement.
                    journals = len(t["jobs"]) * execution["max_attempts"] + 1
                    disk += (journals * 65536 + MIB - 1) // MIB
                    if level >= 3:
                        # Up to 256 pinned states and a larger progress journal per launch.
                        disk += 18 * journals
                engine = item["engine"]
                t["engine"] = (
                    engine
                    if engine == "seed-square"
                    else str((path.parent / engine).resolve(strict=True))
                )
                identity.append(file_id(executable(binary, t["engine"])))
            else:
                require("engine" not in item, "native study cannot override worker")
        elif kind in ("fork", "restore", "observe"):
            t["source"] = ref(item["source"])
            parent = tasks[item["source"]] if item["source"] in tasks else existing[t["source"]]
            require(
                parent["kind"] in NATIVE
                and (
                    parent["profile"] != "external"
                    or (kind == "restore" and parent.get("adapter_level", 1) >= 3)
                ),
                "source lacks native recordings",
            )
            identity.append(parent["experiment"])
            if "patch" in item:
                require(parent.get("adapter_level", 1) >= 5, "external patch unavailable")
                patch = item["patch"]
                require(
                    isinstance(patch, dict) and set(patch) == {"field", "expected", "delta"},
                    "invalid external patch",
                )
                require(
                    isinstance(patch["field"], str)
                    and re.fullmatch("[a-zA-Z0-9_]{1,32}", patch["field"]),
                    "invalid external field name",
                )
                for field in ("expected", "delta"):
                    integer(patch[field], -(2**63), 2**63 - 1)
                integer(patch["expected"] + patch["delta"], -(2**63), 2**63 - 1)
                t["patch"] = patch
                identity.append(patch)
            if parent["profile"] == "external":
                for k in ("engine", "profile", "adapter_level", "study", "jobs"):
                    t[k] = parent[k]
                host, disk = parent["host_mib"], parent["disk_mib"]
            elif "plugin" in parent:
                require(
                    parent["kind"] not in ("fork", "replicate", "factorial")
                    and (
                        kind == "restore"
                        and "edge_cap" not in item
                        or kind == "fork"
                        and parent["profile"] == "environment"
                    ),
                    "unsupported plugin continuation",
                )
                for k in ("plugin", "engine", "input", "profile", "storage"):
                    t[k] = parent[k]
                host, disk = parent["host_mib"], parent["disk_mib"]
            elif kind != "observe":
                require(parent["kind"] != "fork", "fork outputs support observation only")
                if "clock" in parent:
                    t["clock"] = parent["clock"]
                if "cap" in parent:
                    t["cap"] = parent["cap"]
                base = parent.get("storage")
                if base:
                    segments = base.get("segment_bytes_upper_bound", 0) // base["runs"]
                    runs = 3 if kind == "fork" else base["runs"]
                    frame = base["frame_bytes_upper_bound"]
                    if "edge_cap" in item:
                        frame = 28 + 16 * integer(item["edge_cap"], 1, 4096)
                    # Include pinned source copies. A continuation can start
                    # between ticks in the parent's original recording grid.
                    snapshots = (
                        base["snapshot_bytes_upper_bound"] // base["frame_bytes_upper_bound"]
                    )
                    snapshots = (snapshots + base["runs"] - 1) // base["runs"] + 1
                    decisions = base["decision_bytes_upper_bound"] // base["runs"]
                    extra_manifest = 16384 if parent["profile"] == "field" else 4096
                    manifests = base["manifest_bytes_upper_bound"] // base["runs"] + extra_manifest
                    if "cap" in parent:
                        # A growth continuation may raise the capacity of each birth manifest.
                        manifests = max(manifests, snapshots * (4096 + 35 * ((frame - 28) // 16)))
                    t["storage"] = {
                        "runs": runs,
                        "frame_bytes_upper_bound": frame,
                        "snapshot_bytes_upper_bound": runs * frame * snapshots,
                        "decision_bytes_upper_bound": runs * decisions,
                        "manifest_bytes_upper_bound": runs * manifests,
                        "pinned_bytes": runs * frame,
                        "segment_bytes_upper_bound": runs * segments,
                        "projected_bytes": runs
                        * (frame * (snapshots + 1) + decisions + manifests + segments),
                    }
                for k in ("profile", "backend"):
                    t[k] = parent[k]
                host, device, disk = (parent[k] for k in ("host_mib", "device_mib", "disk_mib"))
            if kind == "fork" and t["profile"] == "environment":
                from . import branch

                data = read(path.parent / item["plan"])
                total += len(data.encode())
                branch.plan(t, json.loads(data, object_pairs_hook=unique), parent)
                identity.append(t["study"])
            elif kind == "fork":
                require(t["profile"] == "life", "only Life can fork")
                t["input"] = read(path.parent / item["plan"])
                identity.append(json.loads(t["input"], object_pairs_hook=unique))
            if kind == "restore":
                step = item["step"]
                t["step"] = step if step == "latest" else integer(step, 0)
                identity.append(step)
                if "plugin" in parent:
                    require(
                        step == "latest"
                        or step
                        <= (
                            t["plugin"]["stop"]
                            if t["profile"] in ("composition", "environment")
                            else json.loads(t["input"])[
                                "steps" if t["profile"] == "sdk" else "stop"
                            ]
                        ),
                        "step exceeds horizon",
                    )
                    t["study"] = digest(identity)
                    t["jobs"] = [{"run_id": digest([t["study"], 0])}]
                if "edge_cap" in item:
                    require("cap" in t, "edge cap requires growth")
                    t["cap"] = t["edge_cap"] = integer(item["edge_cap"], t["cap"] + 1)
                    identity.append(t["edge_cap"])
        elif kind == "discovery" and "design" in item:
            from discovery import templates

            t["discovery_budget"] = templates.plan(item["design"])["budget"]
            identity.append(item["design"])
            t["input"] = encode(item["design"])
            disk = 64
        elif kind == "resource_panel":
            from engines.coupled.panel import validate

            config = validate(item.get("design"))
            identity.append(config)
            t["input"] = encode(config)
            disk = 64
        elif kind == "learner":
            from .learner import bind as bind_learner

            config = bind_learner(registry, item["provider"], path.parent / item["input"])
            t["learner"] = config["provider"]
            identity.append([config["provider"], config["protocol"]])
            t["input"] = encode(config)
            host, disk = 256, 32
        elif kind == "mesh":
            from .mesh import load

            mesh = load(path.parent / item["input"])
            config = dict(mesh.model, steps=mesh.steps)
            t["mesh_estimate"] = mesh.estimate
            t["input"] = encode(config)
            identity.append(config)
            host, disk = 256, 64
        elif kind == "symbolic":
            from engines.symbolic.reducer import Arena, validate

            from .symbolic import load

            model = validate(load(path.parent / item["input"]))
            t["symbolic_estimate"] = Arena(model).estimate()
            identity.append(model)
            t["input"] = encode(model)
        elif kind == "evaluate":
            t["input"] = read(path.parent / item["input"])
            identity.append(json.loads(t["input"], object_pairs_hook=unique))
        if kind in MODULES:
            identity.extend(file_id(ROOT / a) for a in MODULES[kind][2])
        require(
            kind
            not in (
                "discovery",
                "distributed",
                "autopsy",
                "combination",
                "chemistry",
                "resource_panel",
            )
            or t["max_attempts"] == 1,
            "workflow owns retry policy",
        )
        if "storage" in t:
            projected = t["storage"]["projected_bytes"]
            # Size default reservations for 85% use plus coordinator metadata.
            minimum = max(disk, 2 + (projected + MIB - 1) // MIB)
            disk = integer(
                item.get("disk_mib", default_disk(projected, disk)),
                minimum,
            )
            t["writer_policy"] = {
                "limit_bytes": (
                    disk * MIB
                    - t["storage"].get("pinned_bytes", 0)
                    - t["storage"].get("segment_bytes_upper_bound", 0)
                )
                // t["storage"]["runs"],
                "reserve_bytes": reserve * MIB,
                "warn_percent": warn,
                "protect_percent": protect,
            }
        t.update(
            host_mib=integer(item.get("host_mib", host), host),
            device_mib=device,
            disk_mib=integer(item.get("disk_mib", disk), disk),
        )
        require(
            all(t[k] <= limits[k] for k in ("host_mib", "device_mib", "disk_mib")),
            t["key"] + " exceeds capacity",
        )
        total += len(t.get("input", "").encode())
        require(total <= 16 * MIB, "submission inputs exceed 16 MiB")
        t["experiment"] = digest(identity)
        t["implementation"] = implementation(binary, t)
        if "forecast" in item:
            from .calibration import bind

            bind(t, item["forecast"])
        if design is not None:
            prior = seen.get(t["study"])
            require(
                prior is None or design["method"] == "random",
                f"duplicate normalized {design['method']} points {prior} and {key}",
            )
            t["proposal"] = {
                "ordinal": len(tasks),
                "duplicate_of": prior,
                "method": design["method"],
                "seed": design.get("seed"),
                "version": 1,
            }
            seen.setdefault(t["study"], key)
        tasks[key] = t
    reserved = sum(t["disk_mib"] * t["max_attempts"] for t in tasks.values())
    require(reserved <= limits["disk_mib"], "disk reservations exceed project limit")
    return {
        "name": batch,
        "limits": limits,
        **(
            {"design": {k: v for k, v in design.items() if k not in ("recipe", "engine")}}
            if design is not None
            else {}
        ),
        "tasks": list(tasks.values()),
        "reserved_mib": reserved,
        "budget_warning": reserved * 100 >= limits["disk_mib"] * warn,
    }
