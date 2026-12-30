"""Revisioned Studio edits. Keep authored bytes separate from compiler projections."""

import copy
import difflib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from .plan import MIB, ROOT, compile_plan, require, unique
from .process_graph import inspect_links
from .project import Project
from .studio import ERRORS, queue_example


def pointer(path):
    return "".join("/" + str(k).replace("~", "~0").replace("/", "~1") for k in path)


def fields(value, path=()):
    if isinstance(value, (list, dict)):
        for k, item in enumerate(value) if isinstance(value, list) else value.items():
            yield from fields(item, (*path, k))
    else:
        yield path, value


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def difference(before, after):
    return "".join(
        difflib.unified_diff(
            before.splitlines(True), after.splitlines(True), "Imported", "Draft", n=2
        )
    )


def scalar_end(raw, start, old):
    # Replace only one token. For ambiguous YAML, refuse the write rather than
    # reserializing a document with different trivia or changing an alias.
    if raw[start : start + 1] in (b'"', b"'"):
        quote = raw[start]
        i = start + 1
        while i < len(raw):
            if quote == 34 and raw[i] == 92:
                i += 2
            elif raw[i] == quote:
                if quote == 39 and raw[i + 1 : i + 2] == b"'":
                    i += 2
                else:
                    return i + 1
            else:
                i += 1
    if isinstance(old, str) and old and raw.startswith(old.encode(), start):
        return start + len(old.encode())
    if not isinstance(old, str):
        match = re.match(rb"[^\s,}\]#]+", raw[start:])
        if match:
            return start + match.end()
    raise ValueError("Use Source to edit this YAML representation")


def water_folder(binary):
    folder = binary / "sdk-templates/environment"
    if folder.exists():
        return folder
    return binary.parent / "share/biosphere/sdk-templates/environment"


class Draft:
    def __init__(self, binary, source, water=False):
        self.binary = Path(binary)
        self.water = water
        self.original = self.source = source
        self.history = []
        self.revision = 0
        self.preview = self.initial = None
        self.ports = {}
        self.schema = json.loads((ROOT / "protocols/study-v1.schema.json").read_bytes())["$defs"]
        if water:
            folder = water_folder(self.binary)
            self.template = folder
            try:
                config = json.loads(source).get("config")
            except (ValueError, AttributeError):
                config = None
            is_field = isinstance(config, dict) and "field" in config
            self.manifest = json.loads(
                (folder / ("field-project.json" if is_field else "project.json")).read_bytes()
            )
            nodes = self.manifest["tasks"][0]["plugin"]["environment"]
            for asset in self.manifest["extensions"]:
                info = json.loads((folder / asset).read_bytes())
                for alias, node in nodes.items():
                    if info["id"] == node["coupler"]["id"]:
                        for side, group in info["ports"].items():
                            for key, spec in group.items():
                                self.ports[alias + "/" + key] = dict(spec, output=side == "outputs")
        self.validate()
        if self.preview:
            self.initial = self.resolved()

    def constraints(self, path):
        model = (self.document or {}).get("model")
        if not isinstance(model, dict) or self.water:
            return {}
        rule = next(
            (
                r
                for r in self.schema.values()
                if r.get("properties", {})
                .get("model", {})
                .get("properties", {})
                .get("engine", {})
                .get("const")
                == model.get("engine")
                and "engine" in model
            ),
            {},
        )
        for step in path:
            if "$ref" in rule:
                rule = self.schema[rule["$ref"].split("/")[-1]]
            rule = (
                rule.get("items", {})
                if isinstance(step, int)
                else rule.get("properties", {}).get(step, {})
            )
        if "$ref" in rule:
            rule = self.schema[rule["$ref"].split("/")[-1]]
        return rule

    def cli(self, *args):
        p = subprocess.run(
            [self.binary / "biosphere", *args], capture_output=True, timeout=130, check=False
        )
        require(p.returncode == 0, p.stderr.decode(errors="replace").strip()[:2048])
        return json.loads(p.stdout)

    def parse(self, path, source):
        require(len(source.encode()) <= MIB, "Draft exceeds 1 MiB")
        path.write_bytes(source.encode())
        result = self.cli("draft-source", path)
        if self.water:
            require(
                encode(json.loads(source, object_pairs_hook=unique)) == encode(result["document"]),
                "Use JSON for water recipes",
            )
        return result

    def water_manifest(self, folder):
        manifest = copy.deepcopy(self.manifest)
        manifest["tasks"][0]["recipe"] = "recipe.json"
        manifest["extensions"] = [str(self.template / name) for name in manifest["extensions"]]
        (folder / "recipe.json").write_bytes(self.source.encode())
        path = folder / "project.json"
        path.write_text(encode(manifest))
        return path

    def check_ports(self):
        self.issues.extend(
            inspect_links(
                self.ports, self.document.get("links", {}), self.document.get("lags", {})
            )[0]
        )

    def wire(self, revision, dst, src, lag=1):
        require(
            self.water and self.document is not None and revision == self.revision,
            "Stale or unparsed draft",
        )
        require(dst in self.ports and not self.ports[dst]["output"], "Unknown input")
        doc = copy.deepcopy(self.document)
        links = doc.setdefault("links", {})
        lags = doc.get("lags", {})
        require(
            isinstance(links, dict) and isinstance(lags, dict), "Repair links and lags in Source"
        )
        if src is None:
            links.pop(dst, None)
        else:
            require(src in self.ports and self.ports[src]["output"], "Unknown output")
            links[dst] = src
        if src is not None and lag != 1:
            doc.setdefault("lags", {})[dst] = lag
        else:
            lags.pop(dst, None)
        self.replace(revision, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")

    def validate(self):
        self.document = None
        self.locations = {}
        self.issues = []
        try:
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                path = folder / "study.yaml"
                parsed = self.parse(path, self.source)
                require(isinstance(parsed["document"], dict), "Expected a recipe mapping")
                self.document = parsed["document"]
                self.locations = parsed["locations"]
                if self.water:
                    self.check_ports()
                    if self.issues:
                        return
                    plan = compile_plan(self.water_manifest(folder), self.binary)
                    task = plan["tasks"][0]
                    self.preview = {k: task[k] for k in ("profile", "jobs", "storage", "study")}
                    self.preview["tasks"] = len(plan["tasks"])
                    self.last_water = self.document
                else:
                    self.preview = self.cli("plan", path, "--dry-run")
        except ERRORS as exc:
            message = str(exc)
            target = ()
            if self.document:
                for key, _ in fields(self.document):
                    prefix = pointer(key)
                    if (
                        len(key) == 4
                        and key[0] == "treatments"
                        and key[2] == "set"
                        and f"/treatments/{key[1]}/set" in message
                        and str(key[3]) in message
                    ):
                        target = key
                        break
                    if prefix in message and len(prefix) > len(pointer(target)):
                        target = key
            self.issues.append((target, message))

    def resolved(self):
        if not self.preview:
            return {}
        if self.water:
            return self.document if not self.issues else self.last_water
        plan = self.preview
        return {
            **plan["recipe"],
            "effective_models": {
                job["treatment"]: plan["models"][job["model_sha256"]] for job in plan["jobs"]
            },
        }

    def replace(self, revision, source):
        require(revision == self.revision, "Stale draft revision")
        if source == self.source:
            return
        self.history = [*self.history[-31:], self.source]
        self.source = source
        self.revision += 1
        self.validate()

    def undo(self):
        require(self.history, "No earlier revision")
        self.source = self.history.pop()
        self.revision += 1
        self.validate()

    def edit(self, revision, path, value):
        require(revision == self.revision and self.document is not None, "Stale or unparsed draft")
        proposed = copy.deepcopy(self.document)
        parent = proposed
        for k in path[:-1]:
            if self.water and k == "links":
                require(isinstance(parent.get(k), dict), "Restore the links object in Source")
            parent = parent[k]
        key = path[-1]
        raw = self.source.encode()
        if isinstance(parent, dict) and key not in parent:
            start = self.locations[pointer(path[:-1])][0] + 1
            require(raw[start - 1 : start] == b"{", "Use Source to add this mapping entry")
            end = start
            token = encode(key) + ": " + encode(value) + ("," if parent else "")
        else:
            old = parent[key]
            require(type(old) is type(value), "Keep the field type or use Source")
            start = self.locations[pointer(path)][0]
            end = scalar_end(raw, start, old)
            token = encode(value)
        parent[key] = value
        source = (raw[:start] + token.encode() + raw[end:]).decode()
        self.apply_patch(revision, source, proposed)

    def add_arm(self, revision, name, parameter, value):
        require(revision == self.revision and not self.issues, "Stale or invalid draft")
        require(
            self.preview["profile"] == "external"
            and self.document["model"].get("adapter_level", 1) == 1,
            "Requires a batch adapter",
        )
        params = {
            pointer(k): v for k, v in fields(self.document) if k[:2] == ("model", "parameters")
        }
        require(
            parameter in params and type(params[parameter]) is type(value),
            "Expected a typed parameter",
        )
        proposed = copy.deepcopy(self.document)
        arms = proposed["treatments"]
        require(all(a["id"] != name for a in arms), "Duplicate treatment ID")
        arm = {"id": name, "set": {parameter: value}}
        arms.insert(0, arm)
        start, _, column = self.locations["/treatments"]
        raw = self.source.encode()
        if raw[start : start + 1] == b"[":
            start += 1
            token = encode(arm) + ", "
        else:
            require(raw[start : start + 1] == b"-", "Use Source to add a treatment")
            newline = "\r\n" if "\r\n" in self.source else "\n"
            token = "- " + encode(arm) + newline + " " * column
        self.apply_patch(revision, (raw[:start] + token.encode() + raw[start:]).decode(), proposed)

    def apply_patch(self, revision, source, proposed):
        with tempfile.TemporaryDirectory() as tmp:
            parsed = self.parse(Path(tmp) / "draft.yaml", source)
            require(encode(parsed["document"]) == encode(proposed), "Ambiguous edit. Use Source")
        self.replace(revision, source)

    def export(self, path):
        with Path(path).open("xb") as f:
            f.write(self.source.encode())

    def queue(self, revision, root, engine=None):
        require(revision == self.revision and not self.issues, "Draft is invalid or stale")
        require(not root.exists() and not root.is_symlink(), "Choose a new folder")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            if self.water:
                return Project(root, self.binary).submit(self.water_manifest(folder))
            path = folder / "study.yaml"
            path.write_bytes(self.source.encode())
            if self.preview["profile"] == "external":
                require(engine, "Select a trusted simulator")
            return queue_example(self.binary, root, path, engine)
