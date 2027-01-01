"""Local SYS28 worksheet and read-only evidence checks for an installed package."""

import argparse
import hashlib
import json
import platform
import re
import secrets
import tarfile
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
PREFIX = HERE.parents[1]
TASKS = ("starter", "adapter", "recovery", "sdk")
MODES = ("first-use", "returning", "automated")
SCHEMA = "biosphere.first-use.v1"


def require(condition, message="inconsistent task evidence"):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate key")
        return obj

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def installation(archive):
    marker = PREFIX / "biosphere-package.json"
    paths = ("bin/biosphere", "share/biosphere/walkthroughs.md", "share/biosphere/first_use.py")
    hashes = [digest(PREFIX / p) for p in paths]
    if marker.exists():
        require(archive is None, "use the installed offline manifest")
        package = read(marker)
        require(
            package["format"] == "biosphere.offline.v1"
            and [package["files"][p][1] for p in paths] == hashes,
            "installed CLI, guide or recorder differs from package",
        )
        source = "manifest"
    else:
        require(archive is not None, "provide the original package with --archive")
        with tarfile.open(archive, "r:*") as package:
            for name, expected in zip(paths, hashes, strict=True):
                matches = [m for m in package if m.name == name or m.name.endswith("/" + name)]
                require(
                    len(matches) == 1 and matches[0].isfile(), "missing or ambiguous archive member"
                )
                with package.extractfile(matches[0]) as stream:
                    require(
                        hashlib.sha256(stream.read()).hexdigest() == expected,
                        "archive differs from installation",
                    )
        source, marker = "archive", archive
    return {
        "source": source,
        "package_sha256": digest(marker),
        "cli_sha256": hashes[0],
        "guide_sha256": hashes[1],
        "recorder_sha256": hashes[2],
        "system": platform.system(),
        "machine": platform.machine(),
    }


def check_task(work, task):
    # Only fixed relative filenames are inspected. Never execute participant code.
    files = {}

    def path(name):
        target = work / name
        require(target.resolve(strict=True).is_relative_to(work) and target.is_file())
        files[name] = digest(target)
        return target

    def load(name):
        return read(path(name))

    if task == "starter":
        require(load("plan.json")["tasks"][0]["key"] == "first/boundary")
        queued = load("queued.json")
        require(queued["key"] == "first/boundary" and queued["attempts"] == [])
        exported = load("export.json")
        path("archive/migration.json")
        require(files["archive/migration.json"] == exported["migration_sha256"])
        task_history = load("history.json")
        require(
            task_history["key"] == queued["key"]
            and task_history["job"] == queued["job"]
            and task_history["migration_sha256"] == exported["migration_sha256"]
        )
        history = task_history["attempts"][0]["report"]
        require(
            [(r["treatment"], r["value"]) for r in history["runs"]] == [("torus", 5), ("wall", 4)]
        )
    elif task == "adapter":
        report = load("squares/reports/summary.json")
        require([r["value"] for r in report["runs"]] == [1, 4, 9])
        require(
            [a["seed"] for a in report["attempts"]] == [1, 2, 3]
            and report["failed_attempts"] == report["retried"] == 0
        )
        path("adapter")
        require(load("squares/study.lock.json")["binary_sha256"] == files["adapter"])
    elif task == "recovery":
        for name in ("summary.md", "summary.json"):
            path("original-reports/" + name)
            path("crash/reports/" + name)
            require(files["original-reports/" + name] == files["crash/reports/" + name])
        crash = load("crash/reports/summary.json")
        require([a["seed"] for a in crash["attempts"]] == [1, 2, 2, 3])
        require(crash["attempts"][1]["reason"] == "worker_signal")
        require(crash["retried"] == crash["failed_attempts"] == 1)
        require([r["value"] for r in crash["runs"]] == [1, 4, 9])
        parent, child = [load(d + "/reports/summary.json") for d in ("parent", "child")]
        require(
            child["restore"]["parent"] == parent["campaign_id"] and child["restore"]["tick"] == 12
        )
        require(len(parent["life"]) == len(child["life"]) == 2)
        for folder, summary in (("parent", parent), ("child", child)):
            require(len({t["run_id"] for t in summary["life"]}) == 2)
            for trace in summary["life"]:
                run = trace["run_id"]
                require(re.fullmatch("[0-9a-f]{64}", run))
                for tick in range(12, 49, 4):
                    name = f"{folder}/runs/{run}/attempts/1/output/{tick}.life"
                    path(name)
                    require(files[name] == trace["sha256"][str(tick)])
        for a, b in zip(parent["life"], child["life"], strict=True):
            require(len(b["counts"]) == 37 and b["counts"] == a["counts"][12:])
            require(b["sha256"] == {str(i): a["sha256"][str(i)] for i in range(12, 49, 4)})
    else:
        for plugin in ("torus", "count"):
            cache = path(plugin + "/build/CMakeCache.txt").read_text().splitlines()
            require(f"BIOSPHERE_INCLUDE:PATH={PREFIX}/include" in cache)
            require(f"BIOSPHERE_CLI:FILEPATH={PREFIX}/bin/biosphere" in cache)
            suite = ElementTree.parse(path(plugin + "/contract.xml")).getroot()
            tests = suite.findall("testcase")
            require(
                len(tests) == 1
                and tests[0].get("name") == "contract"
                and tests[0].get("status") == "run"
                and all(tests[0].find(tag) is None for tag in ("failure", "error", "skipped"))
            )
        observed = load("counts.json")
        require(
            observed["observer"]["operation"] == "population.v1"
            and observed["observer"]["id"] == "local.population"
        )
        frames = observed["frames"]
        require([f["tick"] for f in frames] == list(range(17)) and frames[0]["value"] == 9)
        require(
            all(
                re.fullmatch("[01]{256}", f["bits"]) and f["value"] == f["bits"].count("1")
                for f in frames
            )
        )
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def blank(mode, identity):
    return {
        "schema": SCHEMA,
        "mode": mode,
        "session": secrets.token_hex(12),
        "installation": identity,
        "queued_seconds": None,
        "tasks": {
            name: {"outcome": "unstarted", "seconds": None, "help": False, "difficulty": "none"}
            for name in TASKS
        },
    }


def review(sheet, identity, work):
    mode = sheet["mode"]
    require(
        mode in MODES
        and set(sheet) == set(blank(mode, identity))
        and sheet["schema"] == SCHEMA
        and re.fullmatch("[0-9a-f]{24}", sheet["session"]),
        "invalid worksheet",
    )
    require(sheet["installation"] == identity, "installation changed")
    require(set(sheet["tasks"]) == set(TASKS), "retain all four tasks")
    rows = {}
    for name in TASKS:
        task = sheet["tasks"][name]
        require(set(task) == {"outcome", "seconds", "help", "difficulty"}, "unexpected task fields")
        state, seconds, helped = task["outcome"], task["seconds"], task["help"]
        require(
            state in ("unaided", "assisted", "failed", "unstarted") and type(helped) is bool,
            "invalid outcome",
        )
        require(
            task["difficulty"]
            in ("none", "instructions", "installation", "command", "output", "other"),
            "invalid difficulty code",
        )
        if state == "unstarted":
            require(
                seconds is None and not helped and task["difficulty"] == "none",
                "invalid unstarted task",
            )
        else:
            require(type(seconds) is int and seconds >= 0, "record elapsed whole seconds")
        completed = state in ("unaided", "assisted")
        if name == "starter":
            queued = sheet["queued_seconds"]
            require(
                (queued is None and not completed)
                or (type(queued) is int and seconds is not None and 0 <= queued <= seconds),
                "invalid queue time",
            )
        row = rows[name] = dict(task)
        if completed:
            require(helped == (state == "assisted"), "assistance conflicts with outcome")
            try:
                row["evidence_sha256"] = check_task(work, name)
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                OSError,
                RuntimeError,
                ElementTree.ParseError,
            ):
                row["verification"] = "unverified"
            else:
                row["verification"] = "verified"
        else:
            row["verification"] = "not-claimed"
    return {**sheet, "tasks": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    start = commands.add_parser("begin")
    start.add_argument("mode", choices=MODES)
    start.add_argument("sheet", type=Path)
    check = commands.add_parser("check")
    check.add_argument("sheet", type=Path)
    check.add_argument("work", type=Path)
    args = parser.parse_args()
    try:
        identity = installation(args.archive)
        if args.action == "begin":
            with args.sheet.open("x") as stream:
                json.dump(blank(args.mode, identity), stream, indent=2)
                stream.write("\n")
            return
        report = review(read(args.sheet), identity, args.work.resolve())
    except (KeyError, TypeError, ValueError, OSError, tarfile.TarError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    if any(row["verification"] == "unverified" for row in report["tasks"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
