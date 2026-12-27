"""Installed C SDK, typed rule placement and read-only Life archive regression."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(sys.argv[1]).resolve()
TARGET = sys.argv[2]
RECEIPT = Path(sys.argv[3])
RULE = ROOT / "sdk/templates/rule.json"


def call(*args, error=None):
    p = subprocess.run(args, capture_output=True, text=True, timeout=45, check=False)
    if error:
        assert p.returncode != 0 and error in p.stderr, (p.stderr, p.stdout)
    else:
        assert p.returncode == 0, (p.stderr, p.stdout)
    return p.stdout


def sdk(cli, *args):
    return json.loads(call(cli, "sdk", *args))


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def reference(spec):
    live = {tuple(p) for p in spec["cells"]}
    result = []
    for tick in range(spec["steps"] + 1):
        sites = [(x, y) for y in range(16) for x in range(16)]
        bits = "".join(str(int(p in live)) for p in sites)
        perimeter = sum(
            ((x + a) % 16, (y + b) % 16) not in live
            for x, y in live
            for a, b in ((0, 1), (1, 0), (-1, 0), (0, -1))
        )
        result.append({"tick": tick, "bits": bits, "value": perimeter})
        nxt = set()
        for x, y in sites:
            count = sum(
                ((x + a) % 16, (y + b) % 16) in live
                for a in (-1, 0, 1)
                for b in (-1, 0, 1)
                if a or b
            )
            if count in spec["survival" if (x, y) in live else "birth"]:
                nxt.add((x, y))
        live = nxt
    return result


SCATTER = """
#include <biosphere.h>
static void step(const BioRule *r, uint8_t *cells) {
    unsigned totals[256] = {0};
    for (int i=0; i<256; ++i) {
        if (!cells[i]) continue;
        for (int y=-1; y<=1; ++y)
            for (int x=-1; x<=1; ++x)
                if (x || y) ++totals[16*((i/16+y+16)%16)+(i+x+16)%16];
    }
    for (int i=0; i<256; ++i) {
        unsigned table=cells[i]?r->survival:r->birth;
        cells[i]=(table & (1u << totals[i]))!=0;
    }
}
"""


def plugin(cli, kind, root, prefix):
    project = root / kind
    sdk(cli, "new", kind, project)
    call("git", "init", "-q", project)
    call(cli, "sdk", "new", kind, project, error="already exists")
    # Change the public identity outside Biosphere. Neither the loader nor the SDK knows this ID.
    for file in ("plugin.c", "manifest.json"):
        p = project / file
        p.write_text(p.read_text().replace("example.", "independent."))
    build = project / "build"
    call("cmake", "-S", project, "-B", build, f"-DCMAKE_PREFIX_PATH={prefix}")
    cache = (build / "CMakeCache.txt").read_text()
    assert f"BIOSPHERE_INCLUDE:PATH={prefix}/include" in cache
    assert f"BIOSPHERE_CLI:FILEPATH={cli}" in cache
    call("cmake", "--build", build)
    call("ctest", "--test-dir", build, "--output-on-failure", "--no-tests=error")
    if kind == "engine":
        # Replace the starter gather stencil with a separately authored scatter implementation.
        (project / "step.h").write_text(SCATTER)
        call("cmake", "--build", build)
        call("ctest", "--test-dir", build, "--output-on-failure", "--no-tests=error")
    bench = sdk(cli, "bench", build)
    assert bench["iterations"] == 256 and bench["elapsed_ns"] > 0
    manifest = build / "manifest.json"
    original = json.loads(manifest.read_text())
    for edit, reason in (
        ({"abi_major": 2}, "incompatible plugin ABI"),
        ({"state_schema": "unknown"}, "incompatible plugin manifest"),
        ({"id": "wrong"}, "invalid plugin descriptor"),
    ):
        manifest.write_text(json.dumps(dict(original, **edit)))
        call(cli, "sdk", "check", build, error=reason)
    if kind == "observer":
        manifest.write_text(json.dumps(dict(original, checkpoint=True)))
        call(cli, "sdk", "check", build, error="checkpoint extension unsupported")
    manifest.write_text(json.dumps(original))
    return build, bench


def migrate(cli, tmp):
    old = tmp / "legacy"
    call(cli, "run", ROOT / "examples/life.yaml", old)
    # Reconstruct the pre-placement protocol from a current run. Only the evidence
    # envelope changes. Scientific outputs must match the actual historical digest.
    current = sdk(cli, "migrate", old, tmp / "current")
    assert all(p["count_backend"] == "cpu" for p in current["historical_placement"])
    assert len(current["source_sha256"]) == 49
    assert sdk(cli, "inspect", tmp / "current") == current
    next((tmp / "current").rglob("12.manifest.json")).write_bytes(b"{}")
    call(cli, "sdk", "inspect", tmp / "current", error="invalid checkpoint manifest")

    def remove_marker(path):
        record = json.loads(path.read_bytes())
        assert record.pop("checkpoint_protocol") == 1
        path.write_text(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")

    remove_marker(old / "study.lock.json")
    summary = old / "reports/summary.json"
    data = json.loads(summary.read_text())
    assert len(data.pop("checkpoints")) == 10
    for i, row in enumerate(data["attempts"]):
        source = old / row["path"]
        remove_marker(source / "input.json")
        for marker in (source / "output").glob("*.manifest.json"):
            marker.unlink()
        path = source / "output/evidence.json"
        trace = json.loads(path.read_text())
        del trace["placement"]
        path.write_text(json.dumps(trace, sort_keys=True, separators=(",", ":")) + "\n")
        outcome = source / "outcome.json"
        updated = json.loads(outcome.read_text())
        updated["evidence_sha256"] = row["evidence_sha256"] = checksum(path)
        outcome.write_text(json.dumps(updated))
        del data["life"][i]["placement"]
    summary.write_text(json.dumps(data))

    def fingerprint(folder):
        return {p.relative_to(folder): checksum(p) for p in folder.rglob("*") if p.is_file()}

    before = fingerprint(old)
    first = tmp / "archive"
    second = tmp / "copy"
    call(cli, "sdk", "migrate", old, old / "nested", error="outside")
    a = sdk(cli, "migrate", old, first)
    b = sdk(cli, "migrate", old, second)
    assert a == b and a["historical_placement"] == [None, None]
    assert current["export_sha256"] == a["export_sha256"]
    assert fingerprint(old) == before and fingerprint(first) == fingerprint(second)
    assert len(a["source_sha256"]) == 39
    assert (
        a["export_sha256"]
        == checksum(first / "history.json")
        == "c1fe60a17be202c06f3144dab6708102c17452808a341c4e91d07637290b4a85"
    )
    call(cli, "sdk", "migrate", old, first, error="fresh destination")
    next(old.rglob("4.life")).write_bytes(b"invalid")
    call(cli, "sdk", "migrate", old, tmp / "bad", error="snapshot mismatch")
    assert not (tmp / "bad").exists()
    old.rename(tmp / "retired")
    assert sdk(cli, "inspect", first) == a
    (first / "history.json").write_bytes(b"{}")
    call(cli, "sdk", "inspect", first, error="modified history")
    return a["export_sha256"]


def project_sdk(cli, tmp, engine, observer, frames):
    def project(*args):
        return json.loads(call(cli, "project", *args))

    def inspect(root, key):
        return project("inspect", root, "native/" + key)["attempts"][0]["report"]

    sand = cli.parent.parent / "share/biosphere/sdk-templates/sandpile"
    registry = project("discover", engine, observer, sand)
    assert {r["id"] for r in registry} == {
        "independent.torus",
        "independent.perimeter",
        "example.sandpile",
    }
    assert (
        project("discover", observer, engine, "--capability", "checkpoint")[0]["id"]
        == "independent.torus"
    )
    assert [
        e["id"] for e in project("discover", observer, engine, "--capability", "checked_read")
    ] == ["independent.torus"]
    call(cli, "project", "discover", engine, engine, error="duplicate provider ID")
    example = json.loads((sand.parent / "native-project.json").read_text())
    task, restore = example["tasks"]
    selector = task["plugin"]
    task["recipe"] = "engine/rule.json"
    doc = {
        "version": 1,
        "name": "native",
        "limits": {"slots": 2, "host_mib": 256, "device_mib": 0, "disk_mib": 96},
        "extensions": ["engine/build", "observer/build", str(sand)],
        "tasks": [task, restore],
    }
    path = tmp / "project.json"

    def save():
        path.write_text(json.dumps(doc))

    selector["engine"]["backend"] = "cuda"
    save()
    call(cli, "project", "plan", path, error="no compatible engine")
    del selector["engine"]["backend"]
    save()
    selector["observer"]["measurement_type"] = "int64"
    save()
    call(cli, "project", "plan", path, error="no compatible observer")
    selector["observer"]["measurement_type"] = "uint64"
    save()
    manifest = engine / "manifest.json"
    original = manifest.read_text()
    manifest.write_text(json.dumps(dict(json.loads(original), checkpoint=False)))
    call(cli, "project", "plan", path, error="no compatible engine")
    manifest.write_text(original)

    # A second ABI 1.0 observer with another ID and the full uint64 range.
    wide = tmp / "wide"
    sdk(cli, "new", "observer", wide)
    source = wide / "plugin.c"
    source.write_text(source.read_text().replace("*value = count;", "*value = UINT64_MAX;"))
    call("cmake", "-S", wide, "-B", wide / "build", f"-DCMAKE_PREFIX_PATH={cli.parent.parent}")
    call("cmake", "--build", wide / "build")
    doc["extensions"].append("wide/build")
    save()
    call(cli, "project", "plan", path, error="ambiguous observer")
    selector["observer"]["id"] = "independent.perimeter"
    doc["tasks"].extend(
        [
            dict(task, id="wide", plugin=dict(selector, observer={"id": "example.perimeter"})),
            {
                "id": "sand",
                "kind": "study",
                "plugin": {"engine": {"id": "example.sandpile"}},
                "recipe": str(sand / "recipe.json"),
            },
        ]
    )
    save()
    root = tmp / "lab"
    planned = project("plan", path)["tasks"]
    assert planned[0]["experiment"] != planned[2]["experiment"]
    project("submit", root, path)
    rows = project("run", root)["tasks"]
    assert all(t["state"] == "completed" for t in rows.values())
    for key, start in (("grid", 0), ("suffix", 8)):
        report = inspect(root, key)
        assert report["measurement"] == {"name": "perimeter.v1", "type": "uint64"}
        run = report["runs"][0]
        assert run["samples"] == [f["value"] for f in frames[start:]]
        assert run["views"] == [{"bits": f["bits"], "tick": f["tick"]} for f in frames[start:]]
    assert inspect(root, "wide")["runs"][0]["samples"] == [2**64 - 1] * 17
    with closing(sqlite3.connect(root / "catalog.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM state_views").fetchone() == (43,)
        assert db.execute(
            "SELECT count(*) FROM measurements WHERE value=?", (str(2**64 - 1),)
        ).fetchone() == (17,)

    # Two ABI observers and a Python observer share each leased world.
    (tmp / "live.py").write_text(
        "def validate(c,p): return True\ndef observe(s,p): return s['bits'].count('1')\n"
    )
    (tmp / "live.json").write_text(
        json.dumps(
            {
                "api": "biosphere.role.v1",
                "id": "test.live",
                "kind": "observer",
                "operation": "live",
                "version": "1",
                "module": "live.py",
                "backend": "cpu",
                "measurement_type": "int64",
                "state_schema": "torus-u8.v1",
            }
        )
    )
    doc["extensions"].append("live.json")
    combo = {
        "engine": selector["engine"],
        "checkpoint_every": 4,
        "observers": {
            "edge": selector["observer"],
            "maximum": {"id": "example.perimeter"},
            "live": {"id": "test.live"},
        },
    }
    doc["tasks"] = [dict(task, plugin=combo), restore]
    save()
    multi = tmp / "multi"
    project("submit", multi, path)
    project("run", multi)
    for key, start in (("grid", 0), ("suffix", 8)):
        r = inspect(multi, key)["runs"][0]
        assert r["series"] == {
            "edge": [f["value"] for f in frames[start:]],
            "maximum": [2**64 - 1] * len(frames[start:]),
            "live": [f["bits"].count("1") for f in frames[start:]],
        }
        assert r["views"] == inspect(root, key)["runs"][0]["views"]

    # A scheduled Python intervention edits a C snapshot before update nine.
    (tmp / "clear.py").write_text(
        "def validate(c,p): return True\ndef apply(s,t,p): return dict(s,bits='0'*256)\n"
    )
    (tmp / "clear.json").write_text(
        json.dumps(
            {
                "api": "biosphere.role.v1",
                "id": "test.clear",
                "kind": "intervention",
                "operation": "clear",
                "version": "1",
                "module": "clear.py",
                "backend": "cpu",
                "state_schema": "torus-u8.v1",
            }
        )
    )
    doc["extensions"].append("clear.json")
    combo.update(
        interventions={"clear": {"id": "test.clear"}}, schedule=[{"tick": 9, "action": "clear"}]
    )
    save()
    edited = tmp / "edited"
    project("submit", edited, path)
    project("run", edited)
    edited_grid = inspect(edited, "grid")["runs"][0]
    edited_tail = inspect(edited, "suffix")["runs"][0]
    assert edited_grid["views"][:9] == inspect(root, "grid")["runs"][0]["views"][:9]
    assert edited_grid["views"][8:] == edited_tail["views"]
    assert edited_tail["decisions"][0]["scheduled"] == ["clear"]
    assert (
        edited_tail["series"]["live"][1:] == [0] * 8
        and edited_tail["series"]["edge"][1:] == [0] * 8
    )
    # Drive the Python sandpile from the last committed C grid, held for two ticks.
    channel = {"type": "bits256", "unit": "cells"}
    for key, schema, inputs, outputs, body in (
        (
            "grid",
            "torus-u8.v1",
            {},
            {"cells": channel},
            "def expose(w,p): return {'cells':w['bits']}\ndef apply(w,s,d,p): return w\n",
        ),
        (
            "pile",
            "height-vector.v1",
            {"frame": channel},
            {"mass": {"type": "uint64", "unit": "grains"}},
            "def expose(w,p): return {'mass':sum(w)}\ndef apply(w,s,d,p):\n    w[3]+=s['frame'].count('1')\n    return w\n",
        ),
    ):
        (tmp / (key + ".py")).write_text("def validate(c,p): return True\n" + body)
        (tmp / (key + ".json")).write_text(
            json.dumps(
                {
                    "api": "biosphere.coupler.v1",
                    "id": "link." + key,
                    "version": "1",
                    "backend": "cpu",
                    "state_schema": schema,
                    "module": key + ".py",
                    "ports": {"inputs": inputs, "outputs": outputs},
                }
            )
        )
        doc["extensions"].append(key + ".json")
    (tmp / "connected.json").write_text(
        json.dumps(
            {
                "config": {
                    "grid": json.loads((tmp / "engine/rule.json").read_text()),
                    "pile": {"sites": 7, "grains": 32},
                },
                "stop": 32,
                "checkpoint_every": 5,
                "links": {"pile/frame": "grid/cells"},
            }
        )
    )
    environment = {
        "grid": {"engine": selector["engine"], "period": 2, "coupler": {"id": "link.grid"}},
        "pile": {"engine": {"id": "example.sandpile"}, "period": 1, "coupler": {"id": "link.pile"}},
    }
    doc["tasks"] = [
        dict(task, recipe="connected.json", plugin={"environment": environment}),
        dict(restore, step=5),
    ]
    save()
    connected = tmp / "connected"
    project("submit", connected, path)
    project("run", connected)
    run = inspect(connected, "grid")["runs"][0]
    heights = [0, 0, 0, 32, 0, 0, 0]
    for tick, event in enumerate(run["exchanges"], 1):
        bits = frames[(tick - 1) // 2]["bits"]
        assert event["signals"]["pile/frame"] == bits
        assert event["ports"]["grid/cells"] == frames[tick // 2]["bits"]
        heights[3] += bits.count("1")
        previous = heights.copy()
        for i, n in enumerate(previous):
            if n >= 2:
                heights[i] -= 2
                if i:
                    heights[i - 1] += 1
                if i < 6:
                    heights[i + 1] += 1
        assert run["series"]["pile/mass"][tick] == sum(heights)
    assert inspect(connected, "suffix")["runs"][0]["exchanges"] == run["exchanges"][5:]

    # A full native composition runs on the grid clock, including the local tick-9 edit.
    environment["grid"].pop("engine")
    environment["grid"]["assembly"] = {k: v for k, v in combo.items() if k != "checkpoint_every"}
    (tmp / "clear.json.plan").write_text(
        json.dumps(
            {
                "step": 10,
                "tick": 16,
                "edit": {"node": "grid", "action": "clear"},
                "outcomes": ["grid/@observer/live", "grid/@observer/maximum", "pile/mass"],
            }
        )
    )
    doc["tasks"].append(
        {"id": "early", "kind": "fork", "source": "grid", "plan": "clear.json.plan"}
    )
    save()
    nested = tmp / "nested"
    project("submit", nested, path)
    project("run", nested)
    nested_run = inspect(nested, "grid")["runs"][0]
    assert nested_run["series"]["grid/@observer/live"] == [
        edited_grid["series"]["live"][t // 2] for t in range(33)
    ]
    assert nested_run["exchanges"][17]["assemblies"]["grid"]["decision"]["scheduled"] == ["clear"]
    assert nested_run["exchanges"][18]["signals"]["pile/frame"] == "0" * 256
    assert inspect(nested, "suffix")["runs"][0]["exchanges"] == nested_run["exchanges"][5:]
    fork = inspect(nested, "early")
    assert fork["runs"][0]["exchanges"] == nested_run["exchanges"][10:]
    assert fork["runs"][2]["exchanges"][6]["signals"]["pile/frame"] == "0" * 256
    assert fork["contrasts"]["grid/@observer/maximum"]["final"]["sham"] == str(2**64 - 1)
    assert fork["contrasts"]["grid/@observer/live"]["first_difference"] == 16
    assert fork["contrasts"]["pile/mass"]["first_difference"] == 17
    doc["tasks"] = [task, restore]
    restore["step"] = "latest"
    save()
    changed = tmp / "changed"
    project("submit", changed, path)
    code = tmp / "engine/plugin.c"
    # Fail the segment containing update 7 once. Restore must use the committed tick 4.
    marker = tmp / "once"
    code.write_text(
        "#include <stdio.h>\n"
        + code.read_text().replace(
            "step(&w->rule, w->state.cells);",
            f'if (w->state.tick == 6 && remove("{marker}") == 0) return BIO_INVALID;\n'
            "        step(&w->rule, w->state.cells);",
        )
    )
    call("cmake", "--build", engine, "--clean-first")

    def failed_run(folder):
        p = subprocess.run(
            [cli, "project", "run", folder], check=False, capture_output=True, timeout=30
        )
        assert p.returncode == 1, p.stderr
        return json.loads(p.stdout)["tasks"]["native/grid"]["attempts"][0]

    assert "native provider changed" in failed_run(changed)["reason"]
    fault = tmp / "fault"
    project("submit", fault, path)
    marker.touch()
    attempt = failed_run(fault)
    assert attempt["latest_common_step"] == 4 and "advance failed" in attempt["reason"]
    assert inspect(fault, "grid")["runs"][0]["views"] is None
    assert inspect(fault, "suffix")["runs"][0]["samples"] == [f["value"] for f in frames[4:]]
    before = checksum(engine / "plugin.so")
    code.write_text(
        code.read_text().replace(
            "*s = w->state;", "*s = w->state; if (s->tick == 8) s->cells[0] ^= 1;"
        )
    )
    call("cmake", "--build", engine, "--clean-first")
    assert checksum(engine / "plugin.so") != before
    damaged = tmp / "damaged"
    project("submit", damaged, path)
    corrupt = failed_run(damaged)
    assert corrupt["latest_common_step"] == 4 and "snapshot differs" in corrupt["reason"]
    for directory in (engine, observer, wide / "build"):
        (directory / "plugin.so").unlink()
    (root / "catalog.sqlite").unlink()
    project("reindex", root)
    assert inspect(root, "grid")["runs"][0]["samples"] == [f["value"] for f in frames]


def acceptance(tmp):
    prefix = tmp / "install"
    assert not tmp.is_relative_to(ROOT)
    call("cmake", "--install", CLI.parent, "--prefix", prefix)
    cli = prefix / "bin/biosphere"
    spec = json.loads(RULE.read_text())
    frames = reference(spec)
    expected = [{"tick": r["tick"], "bits": r["bits"]} for r in frames]
    result = sdk(cli, "rule", RULE, TARGET)
    assert result["backend"] == TARGET and result["device"] and result["frames"] == expected
    assert result["birth_mask"] == 72 and result["survival_mask"] == 12
    receipt = {k: v for k, v in result.items() if k != "frames"}
    receipt["matched_frames"] = len(expected)
    receipt["trajectory_sha256"] = sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    changed = tmp / "alternate.json"
    changed.write_text(json.dumps(dict(spec, birth=[3], survival=[1, 2])))
    alternate = sdk(cli, "rule", changed, TARGET)
    assert alternate["frames"] != expected
    assert [r["bits"] for r in alternate["frames"]] == [
        r["bits"] for r in reference(json.loads(changed.read_text()))
    ]
    receipt["second_rule_frames"] = len(alternate["frames"])
    if TARGET != "cpu":
        return receipt
    engine, eb = plugin(cli, "engine", tmp, prefix)
    consumer = tmp / "consumer"
    call(
        "cc",
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-I",
        prefix / "include",
        ROOT / "tests/contract/lease_consumer.c",
        "-ldl",
        "-o",
        consumer,
    )
    call(consumer, engine / "plugin.so")
    legacy = tmp / "old-engine"
    legacy.mkdir()
    manifest = json.loads((engine / "manifest.json").read_text())
    compiler = [
        "cc",
        "-std=c11",
        "-shared",
        "-fPIC",
        "-I",
        prefix / "include",
        "-I",
        tmp / "engine",
        ROOT / "tests/contract/lease_legacy.c",
        "-o",
        legacy / "plugin.so",
    ]
    # An ABI 1.2 claim requires both the longer descriptor and all three callbacks.
    (legacy / "manifest.json").write_text(json.dumps(manifest))
    for flags in ([], ["-DDECLARED_SIZE=sizeof(BioPlugin)"]):
        call(*compiler, "-DDECLARED_MINOR=2", *flags)
        call(cli, "sdk", "describe", legacy, error="missing checked read operations")
    (legacy / "manifest.json").write_text(json.dumps(dict(manifest, abi_minor=1)))
    call(*compiler)
    assert sdk(cli, "check", legacy)["passed"]
    observer, ob = plugin(cli, "observer", tmp, prefix)
    for edit, error in (
        ({"steps": 25}, "steps"),
        ({"birth": [9]}, "neighbor"),
        ({"cells": [[16, 0]]}, "x"),
        ({"survival": [1, 1]}, "duplicate"),
        ({"width": 16.0}, "width"),
    ):
        changed.write_text(json.dumps(dict(spec, **edit)))
        call(cli, "sdk", "rule", changed, "cpu", error=error)
    call(cli, "sdk", "run", tmp / "missing", observer, RULE, "cuda", error="requires cpu")
    missing = next(
        b for b in ("cuda", "metal") if not (cli.parent / f"biosphere-life-{b}").exists()
    )
    call(cli, "sdk", "rule", RULE, missing, error="unavailable")
    sample = sdk(cli, "run", engine, observer, tmp / "engine/rule.json", "cpu")
    assert sample["frames"] == frames and sample["rule_sha256"] == result["rule_sha256"]
    assert sample == sdk(cli, "run", engine, observer, RULE, "cpu")
    assert sample["engine"]["abi_minor"] == 2 and sample["observer"]["abi_minor"] == 0
    table = prefix / "share/biosphere/sdk-templates/static-table.json"
    normalized = sdk(cli, "normalize", table)
    for module in (engine, legacy):
        table_run = sdk(cli, "run", module, observer, table, "cpu")
        assert table_run["frames"] == frames
        assert table_run["rule_sha256"] == normalized["rule_sha256"]
    project_sdk(cli, tmp, engine, observer, frames)
    receipt.update(engine=eb, observer=ob, history_sha256=migrate(cli, tmp))
    return receipt


with TemporaryDirectory() as directory:
    receipt = acceptance(Path(directory).resolve())
    RECEIPT.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
