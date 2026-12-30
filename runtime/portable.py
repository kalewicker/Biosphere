"""Data-only exchange of CPU discovery templates and optional SDK study examples."""

import hashlib
import json
import tempfile
from pathlib import Path

from .plan import (
    MIB,
    compile_document,
    digest,
    encode,
    integer,
    name,
    read,
    require,
    unique,
)
from .plugin import python_descriptor, validate_python_manifest

FORMAT = "biosphere.template.v1"


def arguments(sub):
    parser = sub.add_parser("template", help="exchange research templates without provider code")
    actions = parser.add_subparsers(dest="operation", required=True)
    pack = actions.add_parser("pack")
    pack.add_argument("manifest", type=Path)
    pack.add_argument("destination", type=Path)
    pack.add_argument(
        "--optional", type=Path, help="SDK example directory with manifest and recipe"
    )
    for action in ("inspect", "unpack"):
        command = actions.add_parser(action)
        command.add_argument("bundle", type=Path)
        command.add_argument("--provider", type=Path, help="local SDK example directory")
        if action == "unpack":
            command.add_argument("destination", type=Path)


def document(raw):
    value = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(value, dict), "expected JSON object")
    return value


def serialized(value):
    return (encode(value) + "\n").encode()


def assets(project, binary):
    from discovery import model, templates

    # Accept no selectors, extensions, engine paths, or additional tasks.
    require(
        set(project) == {"version", "name", "limits", "tasks"}
        and type(project["version"]) is int
        and project["version"] == 1,
        "expected one v1 research template",
    )
    name(project["name"])
    limits = project["limits"]
    require(
        isinstance(limits, dict) and set(limits) == {"slots", "host_mib", "device_mib", "disk_mib"},
        "invalid limits",
    )
    for key, value in limits.items():
        integer(value, 0 if key == "device_mib" else 1)
    tasks = project["tasks"]
    require(
        isinstance(tasks, list) and len(tasks) == 1 and isinstance(tasks[0], dict),
        "expected one task",
    )
    task = tasks[0]
    require(
        set(task) in ({"kind", "id"}, {"kind", "id", "design"}) and task["kind"] == "discovery",
        "expected discovery task",
    )
    name(task["id"])
    compile_document(Path("project.json"), binary, project)
    files = {
        "project.json": serialized(project),
        "discovery-e07.json": model.SETTINGS,
        "protocol.md": model.DESIGN,
    }
    if "design" in task:
        # Store generated inputs so another installation must reproduce them before use.
        plan = templates.plan(task["design"])
        files["starts.json"] = serialized(plan["starts"])
        files["proposals.json"] = serialized(plan["proposals"])
    return files


def provider(folder):
    path = folder.resolve(strict=True) / "manifest.json"
    data = document(read(path))
    name(data["module"])
    require(
        not path.is_symlink() and not (path.parent / data["module"]).is_symlink(),
        "linked provider file",
    )
    spec, _ = python_descriptor(path, data)
    return spec


def recipe(raw):
    data = document(raw)
    require(
        set(data) == {"config", "stop", "checkpoint_every"} and isinstance(data["config"], dict),
        "invalid optional recipe",
    )
    integer(data["checkpoint_every"], 1, integer(data["stop"], 1, 256))
    return serialized(data)


def lock(files, spec):
    return {
        "format": FORMAT,
        "assets": {
            k: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in files.items()
        },
        "optional": spec,
    }


def publish(destination, files):
    destination = destination.absolute()
    require(not destination.exists() and not destination.is_symlink(), "choose a new destination")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        stage = Path(folder) / "template"
        stage.mkdir()
        for key, raw in files.items():
            require(len(raw) <= 4 * MIB, "oversized template asset")
            (stage / key).write_bytes(raw)
        require(not destination.exists() and not destination.is_symlink(), "destination appeared")
        stage.rename(destination)


def load(folder, binary):
    require(folder.is_dir() and not folder.is_symlink(), "expected template directory")

    def asset(key):
        path = folder / key
        require(
            not path.is_symlink() and path.is_file() and path.stat().st_size <= 4 * MIB,
            f"missing, linked or oversized asset {key}",
        )
        return path.read_bytes()

    metadata = document(asset("lock.json"))
    require(metadata.get("format") == FORMAT, "unsupported template version")
    files = assets(document(asset("project.json")), binary)
    spec = metadata["optional"]
    if spec is not None:
        require(isinstance(spec, dict), "invalid optional provider lock")
        descriptor = dict(spec)
        sha = descriptor.pop("sha256")
        require(
            isinstance(sha, str)
            and len(sha) == 64
            and all(c in "0123456789abcdef" for c in sha)
            and "module" not in descriptor,
            "invalid optional provider digest",
        )
        validate_python_manifest(dict(descriptor, module="local.py"))
        files["optional.json"] = recipe(asset("optional.json"))
    require(
        encode(metadata) == encode(lock(files, spec)),
        "incompatible template lock or generated assets",
    )
    for key, raw in files.items():
        require(asset(key) == raw, f"template asset differs: {key}")
    require(
        {entry.name for entry in folder.iterdir()} == set(files) | {"lock.json"},
        "unexpected template entry",
    )
    return files, metadata


def resolve(spec, folder):
    info = {"action": "optional study", "id": spec["id"], "version": spec["version"]}
    if folder is None or not (folder / "manifest.json").is_file():
        return dict(info, status="missing", reason="supply the local SDK directory with --provider")
    try:
        actual = provider(folder)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return dict(info, status="incompatible", reason=str(exc))
    changed = sorted(
        k for k in set(actual) | set(spec) if encode(actual.get(k)) != encode(spec.get(k))
    )
    if changed:
        return dict(info, status="incompatible", reason="different " + ", ".join(changed))
    return dict(info, status="available")


def execute(args):
    if args.operation == "pack":
        files = assets(document(read(args.manifest)), args.bin)
        spec = None
        if args.optional:
            spec = provider(args.optional)
            files["optional.json"] = recipe(read(args.optional / "recipe.json"))
        metadata = lock(files, spec)
        publish(args.destination, {**files, "lock.json": serialized(metadata)})
        return metadata
    files, metadata = load(args.bundle, args.bin)
    spec = metadata["optional"]
    result = {
        "template": document(files["project.json"])["name"],
        "lock": metadata,
        "optional": None,
    }
    if spec is not None:
        result["optional"] = resolve(spec, args.provider)
    if args.operation == "unpack":
        files["lock.json"] = serialized(metadata)
        if spec is not None and result["optional"]["status"] == "available":
            # Only the explicitly chosen local path is eligible for later planning.
            files["optional-project.json"] = serialized(
                {
                    "version": 1,
                    "name": "optional",
                    "limits": {
                        "slots": 1,
                        "host_mib": spec["host_mib"],
                        "device_mib": 0,
                        "disk_mib": 128,
                    },
                    "tasks": [
                        {
                            "id": "demo",
                            "kind": "study",
                            "recipe": "optional.json",
                            "plugin": str(args.provider.resolve() / "manifest.json"),
                            "plugin_lock": digest([spec, files["optional.json"].decode()]),
                        }
                    ],
                }
            )
        publish(args.destination, files)
    return result
