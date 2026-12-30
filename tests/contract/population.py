"""EVO04 installed replay, pedigree collapse, extinct branches and contribution edges."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn)


def invoke(*args, fail=False):
    p = subprocess.run(
        [cli, "project", "population", *args], capture_output=True, timeout=15, check=False
    )
    if fail:
        assert p.returncode == 2 and not p.stdout
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def child(parent, tick):
    return digest(["agents.birth.v1", parent, tick])


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from engines.coupled import agents, population, selection
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    source = share / "examples/population.json"
    doc = json.loads(source.read_text())
    report = invoke(source)
    population.verify(report)
    summary = report["summary"]
    assert summary == population.rebuild(report["founders"], report["frames"])
    assert summary["census"] == [4, 3, 2]
    assert summary["extinct_founders"] == ["donor", "sterile"]
    first = child("a", 1)
    second = child("a", 2)
    nodes = summary["individuals"]
    assert nodes["a"]["children"] == [first, second] and nodes["a"]["living_descendants"] == 2
    assert nodes[first]["parents"] == ["a", "b"] and nodes["b"]["living_descendants"] == 1
    assert nodes["donor"]["donations"] == [
        {"tick": 1, "child": first, "edit": "patch", "retained": 2}
    ]
    assert nodes["donor"]["children"] == [] and nodes["donor"]["extinct"] == 1
    assert nodes["sterile"]["rejections"] == 1 and child("sterile", 1) not in nodes
    assert report["frames"][0]["births"][0]["transfers"][0]["retained"] == [[2, 1], [3, 2]]
    assert nodes["a"]["died"] == 2 and nodes["a"]["extinct"] is None
    # Mate siblings and retire both. The shared grandchild counts only once.
    join = {
        "actions": [
            {
                "agent": first,
                "birth": 1,
                "death": "pool",
                "inheritance": {
                    "cross": {"mate": second, "prefix": 1, "start": 1, "length": 2},
                    "components": {},
                    "learned": {},
                },
            },
            {"agent": second, "death": "pool"},
        ]
    }
    last = child(first, 3)
    path = tmp / "prior.json"
    path.write_text(json.dumps(report))
    more = tmp / "more.json"
    more.write_text(json.dumps({"previous_sha256": report["history_sha256"], "steps": [join]}))
    continued = invoke(more, path)
    assert continued == population.history(doc["initial"], [*doc["steps"], join])
    family = continued["summary"]["individuals"]
    assert continued["summary"]["survivors"] == [last]
    assert all(family[k]["living_descendants"] == 1 for k in ("a", "b", first, second))
    assert family[last]["living_descendants"] == 0 and family[last]["extinct"] is None
    end = {"actions": [{"agent": last, "death": "pool"}]}
    extinct = population.history(doc["initial"], [*doc["steps"], join, end, {"actions": []}])
    assert extinct["summary"]["census"] == [4, 3, 2, 1, 0, 0]
    assert extinct["summary"]["extinct_founders"] == ["a", "b", "donor", "sterile"]
    assert all(
        extinct["summary"]["individuals"][k]["extinct"] == 4
        for k in ("a", "b", first, second, last)
    )
    assert extinct["checkpoint"]["state"]["stocks"] == {"pool": 9}

    # A branch can die out while its sibling remains alive.
    branch = population.history(
        doc["initial"], [*doc["steps"], {"actions": [{"agent": first, "death": "pool"}]}]
    )
    assert branch["summary"]["individuals"]["b"]["extinct"] == 3
    assert branch["summary"]["individuals"]["a"]["extinct"] is None
    # Transfer can be completely removed by a later edit. Keep the historical event.
    clipped = deepcopy(doc["steps"])
    clipped[0]["actions"][0]["variation"]["edits"].append(
        {"id": "trim", "op": "delete", "at": 2, "length": 2, "chance": [1, 1]}
    )
    out = population.history(doc["initial"], clipped)
    assert out["summary"]["individuals"]["donor"]["donations"][0]["retained"] == 0
    assert out["summary"]["extinct_founders"] == summary["extinct_founders"]
    # Recomputed file hashes cannot turn inconsistent derivations into valid histories.
    for target in ("frames", "summary", "checkpoint", "steps"):
        bad = deepcopy(report)
        bad[target].clear()
        del bad["history_sha256"]
        bad["history_sha256"] = digest(bad)
        reject(population.verify, bad)
    reject(population.verify, report, "0" * 64)
    invoke(more, source, fail=True)
    frames = deepcopy(report["frames"])
    reject(population.rebuild, report["founders"], frames[1:])
    frames[0]["births"][0]["parents"][1] = first
    reject(population.rebuild, report["founders"], frames)
    frames = deepcopy(report["frames"])
    frames[1]["deaths"].append(frames[0]["deaths"][0])
    reject(population.rebuild, report["founders"], frames)
    frames = deepcopy(report["frames"])
    frames[0]["births"][0]["transfers"][0]["donor"] = first
    reject(population.rebuild, report["founders"], frames)

    panel = json.loads((share / "examples/selection.json").read_text())
    before = agents.initial(panel["initial"])
    comparison = selection.compare(before, panel["phase"], panel["policy"])
    for arm, chosen in comparison["arms"].items():
        step = {"selection": panel["policy"], "phase": panel["phase"], "arm": arm}
        observed = population.history(panel["initial"], [step])
        assert observed["checkpoint"] == chosen["checkpoint"]
        assert observed["summary"]["census"] == [4, 4, 6]
        assert observed["frames"][1]["selection"]["selected"] == chosen["selected"]
        assert sorted(b["parent"] for b in observed["frames"][1]["births"]) == chosen["selected"]
    plain = json.loads((share / "examples/agents.json").read_text())
    trace = population.history(plain["initial"], [plain["phase"]])
    assert trace["summary"]["individuals"][child("a", 1)]["parents"] == ["a"]
    assert trace["summary"]["census"] == [2, 2]
