"""DIS09. Installed paired budgets, independent target scoring and nuisance controls."""

import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def invoke(*args, fail=False):
    result = subprocess.run(
        [cli, "project", "curiosity", *args], capture_output=True, timeout=30, check=False
    )
    if fail:
        assert result.returncode == 2 and not result.stdout
    else:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from discovery import search
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    report = invoke()
    path = tmp / "study.json"
    path.write_text(json.dumps(report))
    assert invoke("--verify", path)["verified"]
    assert report["calibration_updates"] == 8 * 12 * 256
    assert report["context"]["model"] == digest(report["model"])
    assert report["model"]["training_ids"] == sorted(report["training"])
    for key, feature in report["model"]["features"].items():
        y = [r[key.removeprefix("latent_") + "12"] for r in report["training"].values()]
        for axis, w in feature["weights"].items():
            x = [r[axis] for r in report["training"].values()]
            assert w == sum(
                (u - v) * (a - b)
                for i, (u, a) in enumerate(zip(x, y, strict=True))
                for v, b in zip(x[:i], y[:i], strict=True)
            )
    controls = report["controls"]
    assert len({r["pixels"] for r in controls.values()}) == 4
    assert all(
        r["features"] == controls["original"]["features"]
        and not r["scientific_innovation"]
        and r["distance"] == 0
        for r in controls.values()
    )
    assert [b["hit_difference"] for b in report["blocks"]] == [-1, 1, 2]
    positives = []
    for block in report["blocks"]:
        a, b = (block["arms"][k] for k in ("curiosity", "random"))
        assert a["updates"] == b["updates"] == 24 * 12 * 256
        assert [g["target"] for g in a["goals"]] == [g["target"] for g in b["goals"]]
        assert [p["values"] for p in a["search"]["rounds"][0]["proposals"]] == [
            p["values"] for p in b["search"]["rounds"][0]["proposals"]
        ]
        for arm in (a, b):
            state = arm["search"]
            assert search.Search.restore_state(state).save_state() == state
            assert len(arm["archive"]["members"]) == 24
            bounds = arm["archive"]["scale"]["bounds"]

            def norm(row, bounds=bounds):
                return [(row[k] - lo) / (hi - lo) for k, (lo, hi) in sorted(bounds.items())]

            prior = {}
            proposals = {}
            hits = 0
            for i, entry in enumerate(state["rounds"]):
                proposals.update({p["id"]: p for p in entry["proposals"]})
                current = {r["id"]: norm(r["outcomes"]) for r in entry["results"]}
                positives.extend(r["outcomes"]["confirmed_types"] for r in entry["results"])
                if i:
                    goal = arm["goals"][i - 1]
                    dest = goal["target"]["point"]
                    trained = arm["archive"]["definition"]["descriptor"]["training"]
                    assert dest == norm(trained[goal["target"]["id"]])
                    parents = sorted(prior, key=lambda k: (math.dist(dest, prior[k]), k))[:2]
                    distances = []
                    for k, point in current.items():
                        item = proposals[k]
                        attempt = goal["attempts"][k]
                        d = math.dist(dest, point)
                        distances.append(d)
                        assert attempt["distance"] == d
                        assert attempt["status"] == ("hit" if d <= 0.12 else "miss")
                        assert attempt["novelty"] == min(
                            math.dist(point, x) for x in prior.values()
                        )
                        if arm is a:
                            parent = item["parent"]
                            assert (
                                item["target"] == goal["target"]
                                and parent == parents[item["ordinal"] % 2]
                            )
                            assert attempt["progress"] == math.dist(prior[parent], dest) - d
                            assert [
                                axis
                                for axis, v in item["values"].items()
                                if v != proposals[parent]["values"][axis]
                            ] == [item["mutation"]]
                        else:
                            assert item["parent"] is None and attempt["progress"] is None
                    hits += min(distances) <= 0.12
                prior.update(current)
            assert arm["hits"] == hits
    assert max(positives) > 0
    # Invalid feedback consumes its slot. It cannot enter the next parent pool.
    state = a["search"]
    engine = search.Search(state["spec"])
    for entry in state["rounds"][:2]:
        assert engine.propose(4, state["context"]) == entry["proposals"]
        rows = deepcopy(entry["results"])
        if entry["decision"]["target"]:
            rows[0]["validity"]["complete"] = False
        decision = engine.observe(rows[::-1])
    assert decision["attempts"][rows[0]["id"]] == {"status": "invalid", "reason": "invalid"}
    assert rows[0]["id"] not in decision["ranking"]
    assert search.Search.restore_state(engine.save_state()).save_state() == engine.save_state()
    report["controls"]["recolored"]["scientific_innovation"] = True
    path.write_text(json.dumps(report))
    invoke("--verify", path, fail=True)
