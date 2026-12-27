"""Frozen short selection, paired controls, long calibration and exact split recovery."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engines.assembler import ports
from engines.assembler.world import simulate
from runtime.assembler import detect
from runtime.combination import (
    CALIBRATE,
    CONFIRM,
    EXTRA,
    SHORT,
    midranks,
    prescribe,
    spearman,
    validate,
)
from runtime.plan import digest

CLI = Path(sys.argv[1]).resolve()


def run(*args, code=0):
    p = subprocess.run(
        [CLI, "project", *map(str, args)], capture_output=True, check=False, text=True, timeout=80
    )
    assert p.returncode == code, (p.stderr, p.stdout[-1000:])
    if code == 0:
        return json.loads(p.stdout)


def inputs(row, rotate):
    frames, _ = ports.connect("s1", "r2", row["shuffled_cable"], 1, row["seed"], 48, rotate=rotate)
    return [[e["output"] for e in frame if e["key"][1] in ("init", "feed")] for frame in frames]


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid experiment accepted")


assert midranks([3, 1, 3, 2]) == [3.5, 1, 3.5, 2]
assert spearman([1, 1], [2, 3]) is None
assert abs(spearman([1, 1, 3], [5, 5, 1]) + 1) < 1e-12
assert len({*SHORT, EXTRA, *CALIBRATE, *CONFIRM}) == 13
# Anonymous inverted slot orders exercise the planner without the fixture names.
solo = {
    "alpha": {"supply": (), "demand": tuple("bcda")},
    "beta": {"supply": tuple("abcd"), "demand": ()},
}
assert prescribe(solo, ports.CABLES)["beta-alpha"]["proposal"] == (3, 0, 1, 2)
solo["beta"]["supply"] = tuple("abce")
assert not prescribe(solo, ports.CABLES)
reject(ports.connect, "s1", "r2", (0, 0, 2, 3), 1, 41, 24)
reject(ports.connect, "s1", "r2", (0, 1, 2, 3), 0, 41, 24)

with TemporaryDirectory() as tmp:
    path = Path(tmp) / "result.json"
    summary = run("combination", "--export", path)
    result = json.loads(path.read_bytes())
    assert result.pop("digest") == digest(result) == summary["digest"]
    assert summary["passed"] and all(summary["checks"].values())
    run("combination", "--export", path, code=2)
    short = result["screen"]
    assert len(short["plans"]) == 16 and len(short["rows"]) == 96
    assert len(short["frozen"]) == 16 and len(short["isolated"]) == 8
    assert sum(r.get("allocation") == "random" for r in short["rows"]) == 2
    assert sum(r.get("allocation") == "rank" for r in short["rows"]) == 6
    for pair, p in short["plans"].items():
        assert p["proposal"] != p["random"]
        rows = [r for r in short["rows"] if r["setting"]["pair"] == pair]
        assert {(tuple(r["setting"]["cable"]), r["setting"]["interval"]) for r in rows} == {
            (tuple(p[k]), i) for k in ("proposal", "random") for i in (1, 2, 4)
        }
        for r in rows:
            assert [t["seed"] for t in r["trials"]] == [*SHORT] + (
                [EXTRA] if "allocation" in r else []
            )
            for t in r["trials"]:
                assert t["shuffled"]["offered"] == t["coupled"]["offered"]
                assert t["solo"] == 0
    winner = short["winner"]
    assert winner["pair"] == "s1-r2" and winner["interval"] == 1
    cable = winner["cable"]
    prefix, _ = ports.connect("s1", "r2", cable, 1, 401, 24)
    assert prefix == simulate("connected", 401, 1)[0][:25]
    reject(detect, prefix, 2)
    assert len(detect(prefix, 2, horizon=24)["timeline"]) == 25
    long = result["calibration"]
    assert len(long["comparisons"]) == 16 and long["spearman"] >= 0.7
    for row in long["comparisons"]:
        assert row["key"] == short["frozen"][row["key"].split("/")[0]]["key"]
        assert [t["seed"] for t in row["trials"]] == list(CALIBRATE)
    confirm = result["confirmation"]
    assert [t["seed"] for t in confirm["trials"]] == list(CONFIRM)
    for row in confirm["trials"]:
        assert (
            row["reference"]
            == row["coupled"]["history"]
            == digest(simulate("connected", row["seed"], 1)[0])
        )
        assert row["coupled"]["delivered"] == 196
        assert row["reverse"]["depth"] == row["coupled"]["depth"]
        assert row["reverse"]["constructed"] == row["coupled"]["constructed"]
        assert row["volume_matched"]["delivered"] == row["shuffled"]["delivered"]

        same, rotating = inputs(row, False), inputs(row, True)
        assert list(map(len, same)) == list(map(len, rotating))
        if row["shuffled"]["delivered"]:
            assert len({k for batch in rotating for k in batch}) == 4
    short["winner"]["interval"] = 4
    reject(validate, ports, [], short)
    root = Path(tmp) / "campaign"
    run("submit", root, ROOT / "examples/combination.json")
    task = run("run", root)["tasks"]["pairing/select"]
    assert task["state"] == "completed"
    report = root / "attempts" / task["attempts"][0]["id"] / "result/report.json"
    assert report.read_bytes() == path.read_bytes()
