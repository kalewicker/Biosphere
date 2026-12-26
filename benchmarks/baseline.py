"""Reproduce the frozen CPU scientific baseline in disposable campaigns."""

import argparse
import json
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import causal_record as audit

from discovery import e07
from engines.coupled import study as coupled
from engines.neural import study as neural
from runtime import provenance, regulation
from science.measurements import analyze
from science.specimens import worlds

SOURCE = "4fe75fc32cae402c509402465bf1d530b49dfdca"
RECEIPT = ROOT / "benchmarks/receipts/baseline-4fe75fc.json"
EX = ROOT / "examples"


def read(path):
    return json.loads(path.read_bytes())


def hashes(frames):
    return [sha256(raw).hexdigest() for raw in frames]


def capture(bins, root, name, arm=None, parent=None):
    campaign = root / name
    graph = provenance.build(
        bins / "biosphere-trace", campaign, arm, [root / parent] if parent else []
    )
    audit.identities(graph.events, graph.root)
    summary = read(campaign / "reports/summary.json")
    (attempt,) = [a for a in summary["attempts"] if a["attempt_id"] == graph.sources[-1]["attempt"]]
    folder = campaign / attempt["path"]
    out = folder / "output"
    ev = read(out / "evidence.json")
    ticks = range(graph.sources[-1]["start"], graph.sources[-1]["through"] + 1)
    frames = [(out / f"{t}.{graph.kind}").read_bytes() for t in ticks]
    audit.check(hashes(frames) == [ev["sha256"][str(t)] for t in ticks], "off/on digest")
    return graph.events, frames, read(folder / "input.json")


def reject(reason, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError as e:
        if str(e) == reason:
            return
        raise
    raise ValueError("negative control escaped: " + reason)


def native(bins, tmp):
    def run(*args, code=0):
        r = subprocess.run(
            [bins / "biosphere", *args], capture_output=True, timeout=60, check=False
        )
        audit.check(r.returncode == code, str(args) + r.stderr.decode()[-500:])

    run("run", EX / "acceptance/E01/study.yaml", tmp / "square", "--engine", bins / "seed-square")
    square = read(tmp / "square/reports/summary.json")
    traces = {}
    results = {"E01": [r["value"] for r in square["runs"]], "traces": traces}

    def record(name, arm=None, parent=None):
        events, frames, job = capture(bins, tmp, name, arm, parent)
        label = name + "." + arm if arm else name
        traces[label] = {"events": len(events), "sha256": coupled.digest(events)}
        return events, frames, job

    for name in ("life", "organization", "gray-scott", "hypergraph", "growth"):
        recipe = EX / (name + ".yaml")
        if name == "life":
            dense = recipe.read_text().replace(
                "every: 4, reducer: snapshot", "every: 1, reducer: snapshot"
            )
            recipe = tmp / "dense.yaml"
            recipe.write_text(dense)
        run("run", recipe, tmp / name, code=int(name == "growth"))
    run("fork", tmp / "life", EX / "life-fork.json", tmp / "fork")
    run("restore", tmp / "growth", "4", tmp / "child", "--edge-cap", "40")
    for name in ("organization", "life", "gray-scott"):
        field = name == "gray-scott"
        for arm in ["periodic"] if field else ["wall", "torus"]:
            events, frames, job = record(name, arm)
            periodic = arm != "wall"
            audit.grid(events, frames, field, periodic)
            results[name + "." + arm] = hashes(frames)
            if name == "organization":
                continue
            worker = bins / ("biosphere-field" if field else "biosphere-life")
            n = 63 if field else 99
            target = 31 if field else 11
            for i in [0, target]:
                audit.poison(worker, job, frames[0], events[n + i], field)
            event = events[n + target]
            missing = 31 if field else 1
            broken = dict(event, reads=[r for r in event["reads"] if r != [missing, 0]])
            reject("poison changed output", audit.poison, worker, job, frames[0], broken, field)
            bad = events.copy()
            bad[n] = dict(events[n], reads=events[n]["reads"][:-1])
            reject("stencil or producer", audit.grid, bad, frames, field, periodic)
            bad[n] = dict(events[n], writes=[])
            reject("incomplete write", audit.grid, bad, frames, field, periodic)
            bad = events.copy()
            bad[2 * n] = dict(events[2 * n], reads=events[n]["reads"])
            reject("stencil or producer", audit.grid, bad, frames, field, periodic)
            if arm == "torus":
                parent, original = events, frames
    for arm, edit in [("control", None), ("sham", 1), ("intervention", 0)]:
        events, frames, _ = record("fork", arm, "life")
        audit.grid(events, original[:12] + frames, edit=edit)
        results["fork." + arm] = hashes(frames)
        results["alignment." + arm] = audit.compare(parent, events, arm != "intervention")
        if arm != "intervention":
            audit.check(frames == original[12:], "suffix drift")
        if arm == "sham":
            reject(
                "frame 12 mismatch",
                audit.grid,
                events,
                original[:12] + [frames[0][:-1]] + frames[1:],
                edit=1,
            )
            bad = events.copy()
            bad[-1] = dict(events[-1], id="wrong")
            reject("unexplained identity", audit.compare, parent, bad, True)
        if arm == "intervention":
            reject("sham drift", audit.compare, parent, events, True)
            audit.suppress_birth(original[11], frames)
            reject("suppression mismatch", audit.suppress_birth, original[11], original[12:])
            bad = events.copy()
            # Flip an unaffected update at the first post-edit tick.
            index = 13 * 99 + 1
            w = events[index]["writes"][0]
            bad[index] = dict(events[index], writes=[dict(w, value=1 - w["value"])])
            reject("unexplained value", audit.compare, parent, bad)
    swap, frames, _ = record("hypergraph")
    audit.graph(swap, frames, False)
    reject(
        "rival",
        audit.graph,
        swap[:-1] + [dict(swap[-1], decisions=swap[-1]["decisions"][::2])],
        frames,
        False,
    )
    results["H1"] = hashes(frames)
    capped, base, _ = record("growth")
    extended, suffix, _ = record("child", parent="growth")
    audit.check(base[-1] == suffix[0] and capped == extended[: len(capped)], "restore seam")
    audit.graph(capped, base, True)
    audit.graph(extended, base[:-1] + suffix, True)
    reject(
        "split input",
        audit.graph,
        extended[:-1] + [dict(extended[-1], reads=extended[-2]["reads"])],
        base[:-1] + suffix,
        True,
    )
    results["H2"] = hashes(base[:-1] + suffix)
    recipe = (EX / "gray-scott.yaml").read_text()
    variants = {
        "equilibrium": recipe.replace("u: 0.5, v: 0.25", "u: 1, v: 0"),
        "edge": recipe.replace("x: 4, y: 3", "x: 0, y: 0"),
        "custom": recipe.replace("0.035", "0.05")
        .replace("0.065", "0.025")
        .replace("0.16", "0.125")
        .replace("0.08", "0.04")
        .replace("at: 16", "at: 1"),
        "unclipped": recipe.replace("v: 0.25", "v: 2").replace("at: 16", "at: 1"),
    }
    for name, text in variants.items():
        path = tmp / (name + ".yaml")
        path.write_text(text)
        run("run", path, tmp / name)
        _, frames, _ = record(name)
        results["F2." + name] = hashes(frames)
    # Corrupt a non-checkpoint output only after all legitimate parent replays.
    frame = next((tmp / "gray-scott").glob("runs/*/attempts/1/output/1.field"))
    frame.write_bytes(frame.read_bytes()[:-1])
    reject(
        "replay mismatch in 1.field",
        provenance.build,
        bins / "biosphere-trace",
        tmp / "gray-scott",
        None,
        [],
    )
    return results


def profiles(bins, tmp):
    report = e07.run(tmp / "discovery", "run", bins / "biosphere-rules")
    audit.check(report["counts"]["complete"] == 432, "discovery denominator")
    with closing(sqlite3.connect(tmp / "discovery/archive.sqlite")) as db:
        rows = [
            json.loads(s)
            for (s,) in db.execute("SELECT payload FROM events WHERE kind='result' ORDER BY seq")
        ]
    hist = {}
    for r in rows:
        hist.setdefault(r["role"], Counter())[str(sum(bytes.fromhex(r["data"])[-256:]))] += 1
    bundle = coupled.build()
    study = neural.study(bins / "biosphere-neural")
    scores = {}
    for row in study["founders"]:
        scores.setdefault(row["arm"], {})[str(row["founder"])] = row["scores"]["after_B"]
    plan = regulation.design(read(EX / "regulation.json"))
    trials = regulation.experiment(plan["config"])
    rule = ROOT / "sdk/templates/rule.json"
    alternate = tmp / "alternate.json"
    alternate.write_text(json.dumps(dict(read(rule), birth=[3], survival=[1, 2])))
    rules = {}
    for path in (rule, alternate):
        raw = subprocess.check_output([bins / "biosphere", "sdk", "rule", path, "cpu"], timeout=30)
        rules[path.stem] = coupled.digest(json.loads(raw)["frames"])
    _, normalized, _ = analyze(read(EX / "histograms.json")["series"])
    return {
        "BS008_archived": coupled.digest(read(EX / "acceptance/BS008/expected.json")),
        "E06_normalized": coupled.digest(normalized),
        "E12_rules": rules,
        "E07": {
            "final_live_counts": hist,
            "trajectories": coupled.digest([(r["id"], r["data"]) for r in rows]),
        },
        "E08": {arm: coupled.digest(bundle[arm]) for arm in coupled.ARMS},
        "E09": {
            "after_B_correct": scores,
            "states": {k: coupled.digest(v) for k, v in study["states"].items()},
        },
        "E10": {k: hashes(v) for k, v in worlds.sources(bins).items()},
        "regulation": {k: coupled.digest(trials[k]) for k in ("history", "runs")},
    }


def differences(old, new, path=""):
    """Locate the first mismatching tick or nested measurement in each profile."""
    if isinstance(old, dict) and isinstance(new, dict):
        result = []
        for key in sorted(old.keys() | new.keys()):
            name = f"{path}.{key}" if path else key
            if key not in old or key not in new:
                result.append(name)
            else:
                result.extend(differences(old[key], new[key], name))
        return result
    if isinstance(old, list) and isinstance(new, list):
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                return [f"{path}[{i}]"]
    return [] if old == new else [path]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin", type=Path)
    parser.add_argument(
        "--write", type=Path, help="save a separate candidate without replacing any file"
    )
    args = parser.parse_args()
    bins = args.bin.resolve()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        data = {
            "format": 1,
            "reference_revision": SOURCE,
            "native": native(bins, tmp),
            **profiles(bins, tmp),
        }
    if args.write:
        with args.write.open("x") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        expected = read(RECEIPT)
        drift = differences(expected, data)
        audit.check(not drift, "baseline drift: " + str(drift))
        print("CPU baseline matched", SOURCE)


if __name__ == "__main__":
    main()
