"""Counterbalanced E13 mixed-cycle diagnosis using two installed Release builds."""

import argparse
import itertools
import json
import platform
import subprocess
import tempfile
import time
from pathlib import Path

from e13 import check_frames, digest, log_cycle, reports, require
from grids import conditions, read, spread

ARMS = ("baseline", "current", "journal")
ORDER = [list(order) for order in itertools.permutations(ARMS)]
CYCLES = 3
ENGINES = {"life": "life", "field": "gray-scott", "hypergraph": "hypergraph"}
BACKENDS = ["cpu", "metal"]
COMMANDS = [(b, e, op) for b in BACKENDS for e in ENGINES for op in ("run", "reindex")]
PILOTS = Path(__file__).resolve().parent / "receipts"


def install(build, prefix):
    cache = (build / "CMakeCache.txt").read_text()
    require(
        "CMAKE_BUILD_TYPE:STRING=Release" in cache and "BIOSPHERE_PROBE:STRING=metal" in cache,
        "need Release Metal builds",
    )
    subprocess.run(
        ["cmake", "--install", build, "--prefix", prefix], stdout=subprocess.DEVNULL, check=True
    )
    names = ["biosphere"] + [
        f"biosphere-{e}" + suffix for e in ENGINES for suffix in ("", "-metal")
    ]
    return {
        "binaries": {n: digest(prefix / "bin" / n) for n in names},
        "recipes": {
            name: digest(prefix / "share/biosphere/examples" / f"{name}.yaml")
            for name in ENGINES.values()
        },
        "flags": sorted(
            {
                l.strip().removeprefix("FLAGS = ")
                for l in (build / "build.ninja").read_text().splitlines()
                if l.startswith("  FLAGS = ")
            }
        ),
    }


def trial(prefix, home, arm, cycles, expected, device):
    journal = home / "cycle.jsonl"
    record = arm == "journal"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(home)}
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    durations = []
    logs = []
    start = time.perf_counter_ns()
    if record:
        previous = log_cycle(journal, 0, 0, {}, BACKENDS, None)
    for cycle in range(1, cycles + 1):
        row = []
        for backend in BACKENDS:
            for engine, name in ENGINES.items():
                with tempfile.TemporaryDirectory(dir=home) as tmp:
                    root = Path(tmp) / "campaign"
                    recipe = Path(tmp) / "study.yaml"
                    text = (examples / f"{name}.yaml").read_text()
                    recipe.write_text(text.replace("backend: cpu", f"backend: {backend}"))
                    for op in ("run", "reindex"):
                        command = [cli, op, recipe, root] if op == "run" else [cli, op, root]
                        begin = time.perf_counter_ns()
                        subprocess.run(
                            command, check=True, env=env, cwd=home, capture_output=True, timeout=60
                        )
                        row.append(time.perf_counter_ns() - begin)
                        if op == "run":
                            saved = reports(root)
                            doc = json.loads(saved[0])
                            check_frames(doc, engine, backend, expected)
                            for trace in doc[engine]:
                                p = trace["placement"]
                                require(p["policy"] == "require", "placement policy changed")
                                if backend == "metal":
                                    require(p["device"] == device, "mixed device changed")
                        else:
                            require(reports(root) == saved, "report drift")
        durations.append(row)
        if record:
            begin = time.perf_counter_ns()
            previous = log_cycle(journal, begin - start, cycle, expected, BACKENDS, previous)
            logs.append(time.perf_counter_ns() - begin)
    elapsed = time.perf_counter_ns() - start
    return {"arm": arm, "elapsed_ns": elapsed, "command_ns": durations, "journal_ns": logs}


def rate(row):
    return 6 * len(row["command_ns"]) * 1e9 / row["elapsed_ns"]


def summarize(data):
    require(data["command_order"] == [".".join(cmd) for cmd in COMMANDS], "command order drift")
    groups = data["blocks"]
    require([[r["arm"] for r in block] for block in groups] == ORDER, "unbalanced trials")
    rows = [r for block in groups for r in block]
    for stage in ("cold", "warmup"):
        require([r["arm"] for r in data[stage]] == list(ARMS), "incomplete setup")
    for index, r in enumerate(rows + data["cold"] + data["warmup"]):
        n = CYCLES if index < len(rows) else 1
        commands = r["command_ns"]
        logs = r["journal_ns"]
        require(
            len(commands) == n
            and all(len(c) == len(COMMANDS) for c in commands)
            and len(logs) == (n if r["arm"] == "journal" else 0),
            "incomplete timings",
        )
        values = list(itertools.chain.from_iterable(commands)) + logs
        require(
            all(type(v) is int and v > 0 for v in values)
            and type(r["elapsed_ns"]) is int
            and sum(values) <= r["elapsed_ns"],
            "invalid timing",
        )
    require(
        sum(r["elapsed_ns"] for r in rows + data["cold"] + data["warmup"]) <= data["wall_ns"],
        "invalid total duration",
    )
    summary = {}
    for arm in ARMS:
        trials = [r for r in rows if r["arm"] == arm]
        summary[arm] = {
            "campaigns_per_second": spread([rate(r) for r in trials]),
            "command_ms": {
                ".".join(cmd): spread([c[i] / 1e6 for r in trials for c in r["command_ns"]])
                for i, cmd in enumerate(COMMANDS)
            },
        }
    paired = [{r["arm"]: rate(r) for r in block} for block in groups]
    for first, second in (("baseline", "current"), ("current", "journal"), ("baseline", "journal")):
        changes = [100 * (b[second] / b[first] - 1) for b in paired]
        summary[first + "_to_" + second] = {
            "paired_percent": changes,
            "spread": spread(changes),
            "drops_over_10_percent": sum(v < -10 for v in changes),
        }
    summary["journal_ms"] = spread([v / 1e6 for r in rows for v in r["journal_ns"]])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = {
        "schema": "biosphere.e13-comparison.v1",
        "status": "failed",
        "os": platform.platform(),
        "compiler": read("c++", "--version").splitlines()[0],
        "frequency_hz": None,
        "clock": "perf_counter_ns",
        "command_order": [".".join(command) for command in COMMANDS],
        "cold": [],
        "warmup": [],
        "blocks": [],
    }
    with args.output.open("x") as stream, tempfile.TemporaryDirectory() as folder:
        try:
            home = Path(folder).resolve()
            baseline = home / "old"
            current = home / "new"
            data["baseline"] = install(args.baseline, baseline)
            data["current"] = install(args.current, current)
            require(data["baseline"]["recipes"] == data["current"]["recipes"], "recipe drift")
            for arm, filename in (
                ("baseline", "e13-metal-m1-pro.json"),
                ("current", "e13-v2-metal-m1-pro.json"),
            ):
                pilot = json.loads((PILOTS / filename).read_bytes())
                require(
                    data[arm]["binaries"]["biosphere-life-metal"] == pilot["worker_sha256"],
                    "Life worker differs from pilot",
                )
                require(
                    data.setdefault("device", pilot["endurance"]["device"])
                    == pilot["endurance"]["device"],
                    "pilot device changed",
                )
            data["before"] = conditions()
            reference = {}
            start = time.perf_counter_ns()
            for stage, order in [("cold", ARMS), ("warmup", ARMS), *(("blocks", o) for o in ORDER)]:
                group = data[stage]
                if stage == "blocks":
                    group = []
                    data[stage].append(group)
                for arm in order:
                    data["stage"] = f"{stage} {arm}"
                    group.append(
                        trial(
                            baseline if arm == "baseline" else current,
                            home,
                            arm,
                            CYCLES if stage == "blocks" else 1,
                            reference,
                            data["device"],
                        )
                    )
            data["wall_ns"] = time.perf_counter_ns() - start
            data["after"] = conditions()
            data["frames"] = {f"{b}.{e}": v for (b, e), v in reference.items()}
            data["summary"] = summarize(data)
            data.update(status="passed", stage="complete")
        finally:
            stream.write(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
