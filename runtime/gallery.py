"""Starter projects from bundled inputs only. No discovery or execution on open."""

import json
import shutil
import struct
import tempfile
from pathlib import Path

from .plan import ROOT, digest, file_id, read, require
from .project import Project

BUNDLE = ROOT / "examples/gallery"
SLUGS = ("boundary", "pulse", "degree", "competition", "retry", "missing", "capacity")


def card(slug):
    require(slug in SLUGS, "Unknown starter project")
    folder = BUNDLE / slug
    item = json.loads(read(folder / "card.json"))
    require(
        item["slug"] == slug
        and item["revision"] == 1
        and item["minimum_gate"] == "M04"
        and item["data_rights"] == "project_authored"
        and item["expected"]
        and all(item[k] for k in ("title", "question", "world", "change", "surprise", "limit")),
        "Invalid starter metadata",
    )
    require(
        file_id(folder / "study.yaml") == item["study_sha256"], "Starter recipe digest mismatch"
    )
    return item


def cards():
    return [card(slug) for slug in SLUGS]


def create(binary, slug, root):
    item = card(slug)
    root = Path(root).absolute()
    require(not root.exists() and not root.is_symlink(), "Choose a new project directory")
    root.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as folder:
        stage = Path(folder) / "project"
        project = Project(stage, binary)
        project.create(item["title"])
        local = stage / "starter"
        local.mkdir()
        for name in ("study.yaml", "card.json"):
            shutil.copyfile(BUNDLE / slug / name, local / name)
        task = {"id": "model", "kind": "study", "recipe": "study.yaml"}
        if slug in ("retry", "missing"):
            task["engine"] = "seed-square"
        if slug == "degree":
            worker = binary / "gallery-degree"
            if not worker.is_file():
                worker = binary.parent / "libexec/biosphere/gallery-degree"
            task["engine"] = str(worker.resolve(strict=True))
        tasks = [task]
        if slug == "capacity":
            tasks.append(
                {
                    "kind": "restore",
                    "source": "model",
                    "step": "latest",
                    "edge_cap": 40,
                    "id": "child",
                }
            )
        manifest = local / "project.json"
        manifest.write_text(
            json.dumps(
                {
                    "version": 1,
                    "name": "starter",
                    "tasks": tasks,
                    "limits": {"slots": 1, "host_mib": 1024, "device_mib": 512, "disk_mib": 512},
                },
                indent=2,
            )
            + "\n"
        )
        plan = project.submit(manifest)
        require(not root.exists(), "Destination appeared during creation")
        stage.rename(root)
    return plan


def evidence(project, key):
    task = project.inspect("starter/" + key)
    require(task["state"] in ("failed", "completed", "stopped"), "Run the starter tasks first")
    require(len(task["attempts"]) == 1, "Unexpected project attempt count")
    attempt = task["attempts"][0]
    require("report" in attempt, "Missing starter report")
    return attempt["report"], project.root / attempt["path"] / "result"


def measure(project, slug, report, result):
    runs = report["runs"]
    attempts = report["attempts"]
    if slug == "boundary":
        expected = json.loads(read(ROOT / "tests/fixtures/expected.json"))
        require(len(runs) == 2, "Expected two boundary conditions")
        for run, trace, attempt in zip(runs, report["life"], attempts, strict=True):
            name = run["treatment"]
            reference = expected[name]
            require(trace["counts"] == list(map(len, reference)), "Life counts differ")
            require(trace["frames"] == list(range(0, 49, 4)), "Unexpected Life cadence")
            for tick in trace["frames"]:
                header = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, name == "torus", tick)
                grid = bytearray(99)
                for x, y in reference[tick]:
                    grid[y * 11 + x] = 1
                path = result / attempt["path"] / "output" / f"{tick}.life"
                require(path.read_bytes() == header + grid, f"Life frame differs at {tick}")
        return {**{r["treatment"]: r["value"] for r in runs}, **report["comparison"]}
    if slug == "pulse":
        bounds = json.loads(read(ROOT / "tests/fixtures/field_bounds.json"))
        expected = json.loads(read(ROOT / "tests/fixtures/expected.json"))["field"]
        folder = result / attempts[0]["path"] / "output"
        checked = 0
        for step in bounds["steps"]:
            raw = (folder / f"{step}.field").read_bytes()
            require(
                struct.unpack_from("<8sIII", raw) == (b"BSGRAY01", 9, 7, step),
                "Invalid field header",
            )
            for actual, reference in zip(
                struct.iter_unpack("<ff", raw[36:]), expected[str(step)], strict=True
            ):
                for value, ref in zip(actual, reference, strict=True):
                    require(
                        abs(value - ref) <= bounds["absolute"] + bounds["relative"] * abs(ref),
                        f"Field differs from reference at step {step}",
                    )
                    checked += 1
        return {"steps": bounds["steps"], "values_checked": checked}
    if slug == "degree":
        return {r["treatment"]: r["value"] for r in runs}
    if slug == "competition":
        decisions = json.loads(read(result / attempts[0]["path"] / "output/0.matches.json"))
        return {"accepted": decisions["accepted"], "rejected": len(decisions["rejected"])}
    if slug == "capacity":
        child, _ = evidence(project, "child")
        require(
            child["restore"]["parent"] == report["campaign_id"]
            and child["restore"]["tick"] == 4
            and child["completed"] == 1,
            "Expected continuation from the stopped parent",
        )
        return {
            "parent": report["hypergraph"][0]["live_counts"][-1],
            "reason": attempts[0]["reason"],
            "child": child["runs"][0]["value"],
        }
    failed = [a for a in attempts if a["state"] == "failed"]
    require(len(failed) == 1 and failed[0]["ordinal"] == 1, "Expected one failed first attempt")
    values = [r.get("value") for r in runs]
    observed = {"attempts": len(attempts), "values": values, "failed_seed": failed[0]["seed"]}
    if slug == "retry":
        require(
            failed[0]["reason"] == "worker_signal"
            and report["completed"] == 3
            and report["retried"] == 1,
            "Worker crash did not recover",
        )
        observed["sum"] = sum(values)
    else:
        require(
            failed[0]["reason"] == "invalid_output"
            and failed[0]["code"] == 0
            and report["failed"] == 1,
            "Expected a missing result after a successful exit",
        )
        observed["detail"] = failed[0]["detail"]
    return observed


def verify(binary, root):
    project = Project(root, binary)
    local = project.root / "starter"
    item = json.loads(read(local / "card.json"))
    slug = item["slug"]
    require(
        item == card(slug) and file_id(local / "study.yaml") == item["study_sha256"],
        "Starter copy differs from the bundled revision",
    )
    report, result = evidence(project, "model")
    require(file_id(result.parent / "input") == item["study_sha256"], "Attempt used another recipe")
    observed = measure(project, slug, report, result)
    return {
        "slug": slug,
        "revision": item["revision"],
        "study_sha256": report["study_sha256"],
        "expected": item["expected"],
        "observed": observed,
        "passed": observed == item["expected"],
        "report": "reports/summary.md",
        "card_digest": digest(item),
    }


def describe(values):
    return "   ·   ".join(
        k.replace("_", " ").capitalize() + " " + json.dumps(v).replace("null", "missing").strip('"')
        for k, v in values.items()
    )
