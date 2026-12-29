"""MET06 installed class persistence, exposure matching and detector controls."""

import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, error=None, code=0):
    p = subprocess.run([cli, *map(str, args)], capture_output=True, check=False, timeout=45)
    if error:
        assert p.returncode and not p.stdout and error in p.stderr.decode(), p
    else:
        assert p.returncode == code, p.stderr
        if args[0] == "project":
            return json.loads(p.stdout)


def measure(source, *options, error=None):
    if isinstance(source, list):
        path = tmp / "input.json"
        path.write_text(json.dumps({"version": 1, "series": source}))
        source = path
    return call(
        "project", "innovation", source, "--survival", 2, "--seed", 17, *options, error=error
    )


def series(name, words):
    return dict(
        base,
        run=name,
        samples=[
            {"time": i, "counts": Counter(word) if word is not None else None}
            for i, word in enumerate(words)
        ],
    )


def exhaustive(instrument):
    # Direct look-ahead oracle for every six-window history of one class.
    for word in product([None, 0, 1], repeat=6):
        windows = [
            {"time": i, "counts": None if x is None else {"X": 1} if x else {}}
            for i, x in enumerate(word)
        ]
        for h in (1, 2, 4):
            observed = instrument.ledger(windows, h)
            if 1 not in word or word[0] == 1:
                assert not observed["births"]
                continue
            i = word.index(1)
            expected = "pending"
            if None in word[:i]:
                expected = "unassessable"
            else:
                future = word[i + 1 : i + 1 + h]
                broken = next((x for x in future if x != 1), 1)
                if broken is None:
                    expected = "unassessable"
                elif broken == 0:
                    expected = "failed"
                elif len(future) == h:
                    expected = "confirmed"
            (birth,) = observed["births"]
            assert birth["time"] == i and birth["status"] == expected, (word, h, birth)


def fixtures():
    report = measure(examples / "innovation.json")
    (r,) = report["runs"]
    obs = r["observed"]
    assert obs["initial"] == ["A"] and obs["totals"] == {
        "confirmed": 1,
        "failed": 1,
        "pending": 1,
        "unassessable": 0,
    }
    assert [(b["class"], b["time"], b["status"], b["decision"]) for b in obs["births"]] == [
        ("B", 1, "confirmed", 3),
        ("C", 2, "failed", 3),
        ("D", 3, "pending", None),
    ]
    assert r["rate"]["per_window"] == 1 and r["shuffled_rate"]["per_window"] == 0
    assert r["shuffled_counts"] == [{"A": 1}, {"C": 1, "D": 1}, {"A": 1, "B": 1}, {"B": 2}]
    assert measure([base]) == report
    renamed = deepcopy(base)
    for i, s in enumerate(renamed["samples"]):
        s["objects"] = [{"id": f"new-{i}-{k}", "type_id": k} for k in reversed(s.pop("counts"))]
    assert measure([renamed])["runs"] == [r]
    for s in renamed["samples"]:
        s["objects"] += [dict(o, id=o["id"] + "-second") for o in s["objects"]]
    assert measure([renamed])["runs"][0]["observed"] == obs
    renamed["samples"][0]["objects"][1]["id"] = renamed["samples"][0]["objects"][0]["id"]
    measure([renamed], error="duplicate object ID")
    x = series("gapped", ["A", "AB", "AC", None, "ABD", "BCD"])
    del x["samples"][3]
    g = measure([x])["runs"][0]
    assert [b["status"] for b in g["observed"]["births"]] == [
        "failed",
        "unassessable",
        "unassessable",
    ]
    assert g["observed"]["recurrences"] == [{"class": "B", "time": 4}, {"class": "C", "time": 5}]
    assert g["windows"][3]["status"] == "missing" and g["rate"]["per_window"] is None
    x["samples"].insert(3, {"time": 3, "coverage": 0.5, "counts": {"C": 1}})
    assert measure([x])["runs"][0]["observed"] == g["observed"]
    y = series("returned", ["A", "B", "", "B", "B", "B"])
    y["every"] = 3
    for s in y["samples"]:
        s["time"] = 5 + s["time"] * 3
    returned = measure([y])["runs"][0]["observed"]
    assert returned["births"] == [
        {"ordinal": 1, "time": 8, "decision": 11, "class": "B", "status": "failed"}
    ]
    assert returned["recurrences"] == [{"class": "B", "time": 14}]
    first = series("first", ["A", "AB", "BC", "BD", "BD", "BD", "BD"])
    second = series("second", ["A", "AA", "AAA", "AA", "AA", "AA", "AA"])
    matched = measure([first, second])
    assert matched["matched_times"] == [3, 4]
    a, b = matched["runs"]
    assert a["rate"]["per_window"] == 0.5 and a["matched_rate"]["per_window"] == 0.5
    assert b["matched_rate"]["per_window"] == 0 and a["matched_shuffled_rate"]["exposure"] == 2
    for row in (a, b):
        assert [sum(c.values()) for c in row["shuffled_counts"]] == [
            w["population"] for w in row["windows"]
        ]
        assert sum(map(Counter, row["shuffled_counts"]), Counter()) == sum(
            (Counter(w["counts"]) for w in row["windows"]), Counter()
        )
    mismatch = measure([base, series("larger", ["AA", "AAA", "AAA", "AAA"])])
    assert not mismatch["matched_times"] and all(
        r["matched_rate"]["per_window"] is None for r in mismatch["runs"]
    )
    measure([base, dict(second, vocabulary_version="v2")], error="incompatible projections")
    measure([base], "--radius", 1, error="requires descriptors")
    vectors = dict(base, descriptors={"A": [0, 0], "B": [0, 1], "C": [0, 2], "D": [0, 2]})
    grouped = measure([vectors], "--radius", 1)
    assert grouped["classes"] == {"A": "A", "B": "A", "C": "C", "D": "C"}
    assert grouped["runs"][0]["observed"]["totals"] == {
        "confirmed": 0,
        "failed": 0,
        "pending": 1,
        "unassessable": 0,
    }
    measure([dict(base, structural_types=False)], error="structural classes")
    measure([base], "--survival", 0, error="invalid survival")
    invalid = deepcopy(base)
    invalid["samples"][2]["total"] = 9
    row = measure([invalid])["runs"][0]
    assert row["windows"][2]["status"] == "invalid_numeric"
    assert row["observed"]["births"][0]["reason"] == "follow_up_gap"
    assert row["rate"]["per_window"] is None
    complete = series("late-gap", ["A", "B", "B", "B", None, "C"])
    row = measure([complete])["runs"][0]
    assert row["rate"]["per_window"] == 1 and row["observed"]["totals"]["unassessable"] == 1
    assert row["shuffled_counts"] == [w["counts"] for w in row["windows"]]


def native():
    from runtime.innovation import recording

    for name in ("construction", "growth"):
        root = tmp / name
        call("run", examples / (name + ".yaml"), root, code=int(name == "growth"))
        native = measure(root)
        options = ["--run", "wall"] if name == "construction" else []
        archive = call("project", "record", root, *options)
        report = measure(archive["path"], "--recording", "--expect", archive["head"])
        (r,) = report["runs"]
        assert r["provenance"]["head"] == archive["head"]
        measure(archive["path"], "--recording", "--expect", "wrong", error="digest mismatch")
        # Reassign instance labels in each detector's actual observations.
        data = recording(Path(archive["path"]), archive["head"])
        for s in data["samples"]:
            for i, obj in enumerate(reversed(s["objects"])):
                obj["id"] = f"instance/{s['time']}/{i}"
            s["objects"].reverse()
        assert measure([data])["runs"] == [r]
        for s in data["samples"]:
            s["objects"] += [dict(o, id=o["id"] + "-copy") for o in s["objects"]]
            s["total"] *= 2
        assert measure([data])["runs"][0]["observed"] == r["observed"]
        if name == "construction":
            assert native["projection"]["producer"] == "life.live_moore.v1"
            assert report["projection"]["producer"] == "life.component8.translation.v1"
            assert len(native["runs"]) == 2
            assert all(row["rate"]["per_window"] == 0 for row in native["runs"])
            (birth,) = r["observed"]["births"]
            assert birth["status"] == "confirmed" and birth["decision"] == 3
            assert [w["population"] for w in r["windows"]] == [2, 1, 1, 1, 1]
        else:
            assert native["projection"]["producer"] == "ordered.distinct_nodes.v1"
            assert report["projection"]["producer"] == "h2.ordered_nodes.v1"
            assert [w["population"] for w in r["windows"]] == [1, 2, 4, 8, 16]
            assert not r["observed"]["births"] and not native["runs"][0]["observed"]["births"]
            assert r["rate"]["per_window"] == 0


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    base = json.loads((examples / "innovation.json").read_bytes())["series"][0]
    sys.path.insert(0, str(examples.parent / "project-runtime"))
    from science.measurements import innovation

    exhaustive(innovation)
    fixtures()
    native()
