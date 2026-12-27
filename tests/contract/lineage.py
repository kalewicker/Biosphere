"""Persistent H2 birth keys, legacy lineage boundaries and paired draw regression."""

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime import event_rng as rng
from runtime.lineage import children, compare, root_id, step
from runtime.plan import digest, encode, file_id

CLI = Path(sys.argv[1]).resolve()


def call(*args, code=0):
    p = subprocess.run(
        [CLI, *map(str, args)], capture_output=True, text=True, timeout=60, check=False
    )
    assert p.returncode == code, (args, p.stdout[-240:], p.stderr)
    return p.stderr


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(encode(data) + "\n")


def output(root):
    (out,) = root.glob("runs/*/attempts/1/output")
    return out


def manifest(root, t):
    return read(output(root) / f"{t}.manifest.json")


def legacy(root):
    # Recreate the exact v1 graph input and manifest layout on a disposable copy.
    out = output(root)
    for path in (root / "study.lock.json", out.parent / "input.json"):
        doc = read(path)
        del doc["birth_protocol"]
        save(path, doc)
    for marker in out.glob("*.manifest.json"):
        data = read(marker)
        for key in ("birth_ids", "birth_sha256", "lineage"):
            del data[key]
        data["version"] = 1
        save(marker, data)
    ev = read(out / "evidence.json")
    ev["manifest_version"] = 1
    del ev["lineage"]
    save(out / "evidence.json", ev)
    outcome = read(out.parent / "outcome.json")
    outcome["evidence_sha256"] = file_id(out / "evidence.json")
    save(out.parent / "outcome.json", outcome)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid case accepted")


root = root_id([0, 1, 2])
assert root == "d9baebac3693dce80f87a50b0c710121"
a, b = children(root)
assert a["event"] == "fc8e4e808318eef50c56b25c0267d4cff2df148e1d627c04eb82e73babb4bfd8"
key = a["birth_id"]
assert key == "c93179f4af648cb54b05be65bf8c1c70"
assert b["birth_id"] == "45eb29225fa4e6cfc13d9138a611570b"
assert rng.word(17, "h2.priority", key) == 0xC93B98B284D4DCEF
assert rng.word(17, "h2.priority", b["birth_id"]) == 0x9E45C57BA4E86A8A
assert rng.word(17, "h2.priority", a["event"], 1) == 0x47176869D21A5F41
assert rng.bounded(17, "h2.priority", key, 0, 2**63 + 1) == 4497133831001414473
assert 0 <= rng.uniform(17, "h2.priority", key) < 1
assert (
    len(
        {
            rng.word(seed, domain, key, index)
            for seed in (17, 18)
            for domain in ("h2.priority", "test")
            for index in (0, 1)
        }
    )
    == 8
)
rejects(rng.word, 17, "h2.priority", 1)
rejects(rng.word, 17, "h2.priority", key, -1)
rejects(rng.bounded, 17, "h2.priority", key, 0, 0)


with TemporaryDirectory() as directory:
    tmp = Path(directory)
    recipe = (ROOT / "examples/growth.yaml").read_text().replace("edge_cap: 20", "edge_cap: 40")
    for name, offset in [("full", 1), ("offset", 101)]:
        path = tmp / (name + ".yaml")
        path.write_text(recipe.replace("id: 1,", f"id: {offset},"))
        call("run", path, tmp / name)
    full = tmp / "full"
    child = tmp / "child"
    call("restore", full, 3, child)
    seen = set()
    live = [root]
    for t in range(6):
        m = manifest(full, t)
        assert m["version"] == 2 and m["lineage"] == "complete"
        assert m["birth_ids"] == live and m["birth_sha256"] == digest(live)
        assert manifest(tmp / "offset", t)["birth_ids"] == live
        assert manifest(tmp / "offset", t)["sha256"] != m["sha256"]
        if t >= 3:
            assert manifest(child, t)["birth_ids"] == live
        seen.update(live)
        live = [c["birth_id"] for parent in live for c in children(parent)]
    assert len(seen) == 63
    call("project", "trace", child, "--parent", full, "--export", tmp / "trace")
    assert set(read(tmp / "trace")["birth_ids"].values()) == seen
    for name, campaign, keep in [
        ("plain", full, 4096),
        ("shift", tmp / "offset", 4096),
        ("limited", full, 9),
        ("continued", child, 9),
    ]:
        dest = tmp / name
        call(
            "project",
            "lineage",
            campaign,
            "--batch",
            3,
            "--through",
            5,
            "--keep",
            keep,
            "--export",
            dest,
        )
        report = read(dest)
        seal = report.pop("sha256")
        assert seal == digest(report)
        assert report["control"] == report["sham"]
        assert [r["live"] for r in report["control"]] == ([16, 32] if keep == 4096 else [9, 9])
        assert [r["live"] for r in report["suppression"]] == ([15, 30] if keep == 4096 else [9, 9])
        assert report["shared_priorities"] == (46 if keep == 4096 else 32)
    for x, y in [("plain", "shift"), ("limited", "continued")]:
        for arm in ("control", "suppression"):
            assert read(tmp / x)[arm] == read(tmp / y)[arm]
    baseline = read(tmp / "limited")
    assert baseline["simulation_sha256"] == (
        "643c027a2e63603de929608033f8e7484c72628bd2d5e165fb1173b57abb4f7c"
    )
    for threads, sample in product((1, 2, 4), (0, 3, 4096)):
        dest = tmp / f"sample-{threads}-{sample}"
        call(
            "project",
            "lineage",
            child,
            "--batch",
            3,
            "--through",
            5,
            "--keep",
            9,
            "--threads",
            threads,
            "--observer-sample",
            sample,
            "--export",
            dest,
        )
        report = read(dest)
        seal = report.pop("sha256")
        assert seal == digest(report)
        assert report["execution"]["threads"] == threads
        assert report["simulation_sha256"] == baseline["simulation_sha256"]
        assert ("observations" in report) == bool(sample)
        for arm in ("control", "sham", "suppression"):
            assert report[arm] == baseline[arm]
            live = report["initial"]
            for i, row in enumerate(report[arm]):
                for c in row["candidates"]:
                    raw = digest(["rng.v2", report["seed"], "h2.priority", c["birth_id"], 0, 0])
                    assert c["priority"] == raw[:16]
                if sample:
                    observed = report["observations"][arm][i]
                    ranks = []
                    for birth in live:
                        address = digest(["address.v1", "h2", row["batch"], birth, 0])
                        raw = digest(["rng.v2", report["seed"], "stream.observer", address, 0, 0])
                        ranks.append((raw[:16], birth))
                    assert observed["population"] == len(live)
                    assert observed["sample"] == [
                        {"birth_id": birth, "word": raw} for raw, birth in sorted(ranks)[:sample]
                    ]
                live = [c["birth_id"] for c in row["candidates"] if c["accepted"]]
    for flag, value in [
        ("--threads", 0),
        ("--threads", 33),
        ("--observer-sample", -1),
        ("--observer-sample", 4097),
    ]:
        call(
            "project",
            "lineage",
            full,
            "--batch",
            3,
            "--through",
            5,
            flag,
            value,
            "--export",
            tmp / "bad",
            code=2,
        )
        assert not (tmp / "bad").exists()
    report = read(tmp / "plain")
    live = report["initial"]
    assert report["control"][1]["birth_sha256"] == manifest(full, 5)["birth_sha256"]
    first, rows = step(live, 17, 9)
    second, permuted = step(live[::-1], 17, 9)
    assert set(first) == set(second) and sorted(rows, key=str) == sorted(permuted, key=str)
    bad = deepcopy(report["suppression"])
    bad[1]["candidates"][0]["priority"] = "bad"
    rejects(compare, report["control"], bad, live)
    missing = deepcopy(report["suppression"])
    missing[1]["candidates"].pop()
    rejects(compare, report["control"], missing, live)
    target = report["control"][0]["candidates"][3]["birth_id"]
    call(
        "project",
        "lineage",
        full,
        "--batch",
        3,
        "--through",
        5,
        "--suppress",
        target,
        "--export",
        tmp / "manual",
    )
    manual = read(tmp / "manual")
    assert [r["applied"] for r in manual["journal"]] == [False, True]
    assert manual["suppression"][0]["candidates"][3]["accepted"] is False
    assert all(c["parent"] != target for c in manual["suppression"][1]["candidates"])
    assert "admitted" in call(
        "project",
        "lineage",
        full,
        "--batch",
        3,
        "--through",
        5,
        "--suppress",
        root,
        "--export",
        tmp / "bad",
        code=2,
    )
    assert not (tmp / "bad").exists()
    old = tmp / "v1"
    shutil.copytree(full, old)
    legacy(old)
    call("reindex", old)
    call("restore", old, 3, tmp / "migrated")
    call("restore", tmp / "migrated", "latest", tmp / "again")
    assert manifest(tmp / "again", 5)["lineage"] == "truncated"
    assert "complete H2" in call(
        "project",
        "lineage",
        tmp / "migrated",
        "--batch",
        3,
        "--through",
        5,
        "--export",
        tmp / "bad",
        code=2,
    )
    # Resealing a swapped frontier must not defeat semantic verification.
    m = manifest(full, 5)
    m["birth_ids"].reverse()
    m["birth_sha256"] = digest(m["birth_ids"])
    save(output(full) / "5.manifest.json", m)
    call("restore", full, 5, tmp / "corrupt", code=2)
    call("restore", full, "latest", tmp / "fallback")
    assert read(tmp / "fallback/reports/summary.json")["restore"]["tick"] == 4
    assert manifest(tmp / "fallback", 5)["birth_ids"] == manifest(child, 5)["birth_ids"]

    # Largest supported H2 frontier exceeds the old 4 KiB manifest limit.
    path = tmp / "maximum.yaml"
    path.write_text(recipe.replace("edge_cap: 40", "edge_cap: 4096").replace("at: 5", "at: 12"))
    plan = json.loads(subprocess.check_output([CLI, "plan", path], timeout=15))
    call("run", path, tmp / "maximum")
    call("restore", tmp / "maximum", "latest", tmp / "max-child")
    frontier = manifest(tmp / "max-child", 12)
    assert len(set(frontier["birth_ids"])) == 4096
    size = sum(p.stat().st_size for p in output(tmp / "maximum").glob("*.manifest.json"))
    assert size <= plan["storage"]["manifest_bytes_upper_bound"]

    project = read(ROOT / "examples/project.json")
    project["tasks"] = [
        {"id": "growth", "kind": "study", "recipe": str(tmp / "full.yaml")},
        {"id": "expand", "kind": "restore", "source": "growth", "step": "latest", "edge_cap": 4096},
    ]
    save(tmp / "project.json", project)
    plan = json.loads(
        subprocess.check_output([CLI, "project", "plan", tmp / "project.json"], timeout=20)
    )
    storage = plan["tasks"][1]["storage"]
    assert storage["manifest_bytes_upper_bound"] >= (4096 + 35 * 4096) * 6
