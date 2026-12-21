"""Installed C SDK, typed rule placement and read-only Life archive regression."""

import json
import subprocess
import sys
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
    assert sample["engine"]["abi_minor"] == 1 and sample["observer"]["abi_minor"] == 0
    receipt.update(engine=eb, observer=ob, history_sha256=migrate(cli, tmp))
    return receipt


with TemporaryDirectory() as directory:
    receipt = acceptance(Path(directory).resolve())
    RECEIPT.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
