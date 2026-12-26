"""Measure construction independently of population growth and dependency depth."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime.complexity import Depth, Life
from runtime.plan import digest, file_id
from science.measurements.construction import measure

CLI = Path(sys.argv[1]).resolve()
EX = ROOT / "examples"


def node(name, kind, *parents):
    return {"id": name, "type": kind, "links": list(parents), "parts": list(parents)}


def run(*args, code=0):
    p = subprocess.run(
        [CLI, *map(str, args)], text=True, capture_output=True, timeout=60, check=False
    )
    assert p.returncode == code, (args, p.stderr, p.stdout[:400])
    if code == 0 and args[0] == "project":
        return json.loads(p.stdout)
    return p.stderr


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid measurement accepted")


# Distinct balanced subassemblies reach level two, even after tenfold copying.
for copies in (1, 10):
    frames = [[], [], []]
    for n in range(copies):
        frames[0].extend(node(f"{k}{n}", k) for k in "ABCD")
        frames[1].extend(
            [node(f"l{n}", "L", f"A{n}", f"B{n}"), node(f"r{n}", "R", f"C{n}", f"D{n}")]
        )
        frames[2].append(node(f"z{n}", "Z", f"l{n}", f"r{n}"))
    result = measure(enumerate(frames), 0)
    assert result["reuse_depth"] == {
        "status": "valid",
        "maximum": 2,
        "types_per_level": {"0": 4, "1": 2, "2": 1},
    }
    assert result["persistent_novelty"] == 3
    assert result["types"]["Z"]["formations"] == copies

# Joining two copies of a type cannot promote a level. Serial accretion cannot
# climb again after the first two distinct primitives join.
pairs = [[node("x", "X"), node("y", "X")], [node("z", "Z", "x", "y")]]
assert measure(enumerate(pairs), 0)["reuse_depth"]["maximum"] == 0
chain = [[node("a0", "A"), node("b0", "B")]]
for i in range(1, 41):
    chain.append([node(f"a{i}", f"joined{i}", f"a{i - 1}", f"b{i - 1}"), node(f"b{i}", "B")])
assert measure(enumerate(chain), 0)["reuse_depth"]["maximum"] == 1

# One instance must survive. Replacements, gaps and a second derivation
# cannot promote the same type twice.
history = [
    [node("base", "A")],
    [node("b1", "B")],
    [node("b2", "B")],
    [],
    [node("b3", "B")],
    [node("b4", "B", "b3")],
    [node("b5", "B", "b4")],
    [node("b6", "B", "b5"), node("b7", "B", "b5")],
    [node("b8", "B", "b6", "b7"), node("c", "C")],
]
r = measure(enumerate(history), 2)
assert r["timeline"][4]["returned"] == ["B"]
assert r["types"]["B"]["absence_intervals"] == [[3, 3]]
assert r["timeline"][6]["retained_novel"] == ["B"] and r["persistent_novelty"] == 1
assert r["timeline"][-1]["pending"] == ["C"]
assert r["types"]["B"]["destructions"] == 5
assert r["tracks"][-1]["right_censored"]
assert r["tracks"][-2]["merge"] and r["tracks"][-3]["split"]
assert r["tracks"][1]["lifetime_intervals"] == 1
assert r["types"]["B"]["formation_rate"] == 6 / 8
repeated = [
    [node("a", "A"), node("b", "B"), node("c", "C")],
    [node("z", "Z", "a"), node("d", "D", "b", "c")],
    [node("z2", "Z", "z", "d")],
]
assert measure(enumerate(repeated), 0)["types"]["Z"]["confirmation"]["level"] == 0
rejected(measure, [(0, []), (2, [])], 1)
rejected(measure, [(0, [node("x", "X", "missing")])], 1)
rejected(
    Depth().add,
    1,
    [{"key": [1, "life", 0], "id": "a", "reads": [{"producer": "absent"}], "rivals": []}],
    [],
)
periodic = Life({"width": 11, "height": 9, "boundary": "periodic"})
assert periodic.shape([0, 10, 11]) == periodic.shape([0, 1, 12])


# Hold each precursor long enough to meet the default two-interval rule.
settled = []
for types, inputs in [("ABCD", {}), ("LR", {"L": "AB", "R": "CD"}), ("Z", {"Z": "LR"})]:
    for offset in range(3):
        t = len(settled)
        settled.append(
            [
                node(
                    f"{k}{t}",
                    k,
                    *[f"{part}{t - 1}" for part in (k if offset else inputs.get(k, ""))],
                )
                for k in types
            ]
        )
delayed = measure(enumerate(settled), 2)
assert delayed["types"]["Z"]["confirmation"]["level"] == 2
assert delayed["timeline"][7]["pending_novel"] == ["Z"]
assert delayed["timeline"][8]["retained_novel"] == ["Z"]

# Simultaneous first confirmations cannot depend on input iteration order.
for first in ("single", "joint"):
    sources = [node("x", "A"), node("y", "B")]
    products = [node("single", "T", "x"), node("joint", "T", "x", "y")]
    if first == "joint":
        products.reverse()
    tie = measure(enumerate([sources, products]), 0)["types"]["T"]["confirmation"]
    assert tie["candidate_levels"] == [0, 1] and tie["level"] == 0

with TemporaryDirectory() as d:
    tmp = Path(d)
    for name in ("construction", "growth", "hypergraph", "gray-scott", "life"):
        run("run", EX / (name + ".yaml"), tmp / name, code=int(name == "growth"))

    def record(name, *options):
        return run("project", "record", tmp / name, *options)

    def analyze(source, *options, code=0):
        return run(
            "project", "complexity", source["path"], "--expect", source["head"], *options, code=code
        )

    archive = record("construction", "--run", "wall")
    original = file_id(Path(archive["path"]))
    report = analyze(archive)
    assert report["causal_depth"]["maximum"] == 4
    assert report["reuse_depth"]["maximum"] == 0 and report["persistent_novelty"] == 1
    assert report["timeline"][1]["pending"] == report["timeline"][3]["retained_novel"]
    assert report["timeline"][1]["pending"]
    (target,) = [v for v in report["observations"] if v["id"] == "component/1/0"]
    assert target["sites"] == [25, 35, 37, 47] and len(target["parts"]) == 2
    # Independently remove each input component in the real CPU engine.
    for j, parent in enumerate(report["observations"][:2]):
        cells = [[i % 11, i // 11] for i in report["observations"][1 - j]["sites"]]
        path = tmp / f"remove{j}.yaml"
        path.write_text(
            (EX / "construction.yaml")
            .read_text()
            .replace("[[2, 2], [3, 2], [4, 3], [2, 4], [4, 4]]", json.dumps(cells))
        )
        out = tmp / f"remove{j}"
        run("run", path, out)
        summary = json.loads((out / "reports/summary.json").read_bytes())
        (rid,) = [r["run_id"] for r in summary["runs"] if r["treatment"] == "wall"]
        raw = (out / f"runs/{rid}/attempts/1/output/1.life").read_bytes()[28:]
        assert [i for i in target["sites"] if not raw[i]] == target["lost_sites_on_removal"][
            parent["id"]
        ]
    immediate = analyze(archive, "--survival", 0)
    assert immediate["reuse_depth"]["types_per_level"] == {"0": 2, "1": 1}
    assert file_id(Path(archive["path"])) == original
    dest = tmp / "result.json"
    summary = analyze(archive, "--export", dest)
    assert json.loads(dest.read_bytes()) == report and summary["sha256"] == report.pop(
        "sha256"
    ) == digest(report)
    analyze(archive, "--export", dest, code=2)
    assert "digest mismatch" in analyze(dict(archive, head="wrong"), code=2)
    assert "complete recording" in analyze(
        record("life", "--run", "wall", "--budget-bytes", 1), code=2
    )
    assert "full window" in analyze(record("growth", "--level", "births"), code=2)
    growth = record("growth")
    r = analyze(growth, "--survival", 0)
    assert r["causal_depth"]["maximum"] == 4 and r["reuse_depth"]["maximum"] == 0
    assert r["persistent_novelty"] == 0 and r["timeline"][-1]["instances"] == 16
    assert analyze(growth)["reuse_depth"]["status"] == "no_persistent_types"
    r = analyze(record("gray-scott", "--start", 4, "--through", 7))
    assert r["causal_depth"]["maximum"] == 3 and r["causal_depth"]["boundary_input"]
    assert r["reuse_depth"]["status"] == "unsupported"
    r = analyze(record("hypergraph", "--suppress", 1, 10, 20))
    assert r["causal_depth"]["maximum"] == 2 and r["causal_depth"]["rival_links"] == 1
    assert r["ablation"]["treatment_depth"]["maximum"] == 1
    assert r["ablation"]["effects"][0]["changed_edge_values"] == [10, 20, 30]
    assert r["reuse_depth"]["status"] == "unsupported"

    run("fork", tmp / "life", EX / "life-fork.json", tmp / "fork")
    arms = [
        analyze(record("fork", "--parent", tmp / "life", "--run", arm, "--through", 16))
        for arm in ("control", "sham", "intervention")
    ]
    assert [a["causal_depth"]["maximum"] for a in arms] == [4, 4, 5]
    assert arms[0]["causal_depth"]["witness"] == arms[1]["causal_depth"]["witness"]
    assert arms[0]["observations"] == arms[1]["observations"]
    assert arms[1]["causal_depth"]["timeline"][0]["forwarded_edits"] == 1
