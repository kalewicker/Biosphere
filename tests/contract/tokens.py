"""Installed SUB07 token batches, independent count oracle and failed commit checks."""

import json
import subprocess
import sys
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory


def refuse(message, fn, *args):
    try:
        fn(*args)
    except ValueError as exc:
        assert message in str(exc), exc
        return
    raise AssertionError(message)


def invoke(source, previous=None, fail=False):
    cmd = [cli, "project", "tokens", source]
    if previous:
        cmd.append(previous)
    proc = subprocess.run(cmd, capture_output=True, check=False, timeout=10)
    assert proc.returncode == (2 if fail else 0), proc.stderr
    if fail:
        assert not proc.stdout
        return None
    return json.loads(proc.stdout)


def counts(game):
    return game.snapshot()["state"]["counts"]


def rehash(checkpoint):
    checkpoint["sha256"] = digest({k: v for k, v in checkpoint.items() if k != "sha256"})


with TemporaryDirectory() as root:
    tmp = Path(root)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    examples = tmp / "share/biosphere/examples"
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from engines.chemistry.tokens import TokenGame
    from runtime.plan import digest

    source = examples / "tokens.json"
    follow = examples / "tokens-next.json"
    model = json.loads(source.read_text())["model"]
    requests = {"join": 3, "split": 2}
    first = invoke(source)
    assert first["checkpoint"]["state"] == {
        "tick": 1,
        "counts": {"A": 1, "B": 0, "C": 2},
        "enabled": {"join": False, "split": True},
    }
    r = first["receipt"]
    assert r["conserved"] == {"left": 3, "right": 2} and r["net"] == {"A": -2, "B": -2, "C": 2}
    assert r["decisions"]["join"]["accepted"] == 2 and r["decisions"]["split"]["accepted"] == 0
    saved = tmp / "previous.json"
    saved.write_text(json.dumps(first))
    second = invoke(follow, saved)
    assert second["checkpoint"]["state"]["counts"] == {"A": 2, "B": 1, "C": 1}
    game = TokenGame(model)
    assert game.step(dict(reversed(list(requests.items())))) == r
    assert game.snapshot() == first["checkpoint"]
    resumed = TokenGame.restore(game.snapshot(), first["checkpoint"]["sha256"])
    refuse("invalid token checkpoint", TokenGame.restore, game.snapshot(), "wrong")
    assert (
        resumed.step({"join": 1, "split": 1})
        == game.step({"join": 1, "split": 1})
        == second["receipt"]
    )
    assert resumed.snapshot() == game.snapshot() == second["checkpoint"]

    # Each product is unavailable to the other rule, even when both start enabled.
    for a, b, c, join, split in product(range(4), repeat=5):
        fixture = deepcopy(model)
        fixture["stocks"] = {
            k: {"initial": n, "capacity": 8} for k, n in zip("ABC", (a, b, c), strict=True)
        }
        trial = TokenGame(fixture)
        receipt = trial.step({"split": split, "join": join})
        left, right = min(join, a, b), min(split, c)
        assert receipt["decisions"]["join"]["accepted"] == left
        assert receipt["decisions"]["split"]["accepted"] == right
        assert counts(trial) == {
            "A": a - left + right,
            "B": b - left + right,
            "C": c + left - right,
        }
        assert receipt["conserved"] == {"left": a + c, "right": b + c}
        assert TokenGame.restore(trial.snapshot()).snapshot() == trial.snapshot()

    # Conservation alone cannot detect invented products in a model with no declared rows.
    for rows in (model["conserved"], {}):
        trial = TokenGame(dict(model, conserved=rows))
        before = trial.snapshot()
        batch = trial.prepare(requests)
        bad = deepcopy(batch)
        output = next(p for p in bad["postings"] if p["side"] == "produce")
        bad["postings"].append(output)
        refuse("duplicate or incorrect", trial.commit, requests, bad)
        bad["postings"].pop()
        output["delta"] += 1
        refuse("duplicate or incorrect", trial.commit, requests, bad)
        bad["postings"].pop()
        refuse("incomplete", trial.commit, requests, bad)
        bad["decisions"]["join"]["accepted"] = 1
        refuse("reservation mismatch", trial.commit, requests, bad)
        assert before == trial.snapshot()
        trial.commit(requests, batch)
        refuse("stale", trial.commit, requests, batch)

    # A read gate enables three copies. Reserving and returning the same token permits one.
    gated = deepcopy(model)
    gated["stocks"]["gate"] = {"initial": 1, "capacity": 1}
    gated["slots"] = 4
    gated["transitions"] = {
        "free": {"at_least": {"gate": 1}, "consume": {"A": 1}, "produce": {"A": 1}},
        "held": {"consume": {"gate": 1}, "produce": {"gate": 1}},
        "late": {"consume": {"gate": 1}, "produce": {"gate": 1}},
    }
    gated["order"] = ["held", "free", "late"]
    demands = {"free": 3, "held": 3, "late": 3}
    trial = TokenGame(gated)
    batch = trial.prepare(demands)
    assert [batch["decisions"][k]["accepted"] for k in ("free", "held", "late")] == [3, 1, 0]
    omitted = deepcopy(batch)
    omitted["postings"] = [p for p in omitted["postings"] if p["token"] != "gate"]
    refuse("incomplete", trial.commit, demands, omitted)
    receipt = trial.commit(demands, batch)
    assert receipt["reevaluated"] == [] and receipt["net"] == {}
    reverse = TokenGame(dict(gated, order=["late", "held", "free"]))
    assert reverse.step(demands)["decisions"]["late"]["accepted"] == 1

    dynamic = deepcopy(model)
    del dynamic["stocks"]["C"]["initial"]
    dynamic["stocks"]["fixed"] = {"initial": 1, "capacity": 1}
    dynamic["order"] += ["watch", "idle"]
    dynamic["transitions"]["watch"] = {
        "below": {"C": 1},
        "consume": {"fixed": 1},
        "produce": {"fixed": 1},
    }
    dynamic["transitions"]["idle"] = {"consume": {"fixed": 1}, "produce": {"fixed": 1}}
    trial = TokenGame(dynamic)
    before = trial.snapshot()
    refuse("slots exhausted", trial.step, requests)
    assert trial.snapshot() == before
    dynamic["slots"] = 4
    trial = TokenGame(dynamic)
    receipt = trial.step(dict(requests, watch=1))
    assert receipt["generated"] == ["C"] and receipt["decisions"]["watch"]["accepted"] == 1
    assert receipt["reevaluated"] == ["join", "split", "watch"]
    assert trial.step({"watch": 1, "split": 2})["decisions"]["watch"]["accepted"] == 0
    assert trial.snapshot()["state"]["enabled"]["watch"] and counts(trial)["C"] == 0
    assert trial.step(requests)["generated"] == []
    dynamic["stocks"]["C"]["capacity"] = 1
    trial = TokenGame(dynamic)
    before = trial.snapshot()
    refuse("capacity exceeded", trial.step, requests)
    assert trial.snapshot() == before

    refuse("conservation row", TokenGame, dict(model, conserved={"bad": {"A": 1}}))
    signed = TokenGame(dict(model, conserved={"difference": {"A": 1, "B": -1}}))
    assert signed.step(requests)["conserved"] == {"difference": 1}
    refuse("undeclared", TokenGame, dict(model, conserved={"bad": {"ghost": 1}}))
    refuse("exactly once", TokenGame, dict(model, order=["join", "join"]))
    refuse("integer", game.step, {"join": True})
    refuse("unknown transition", game.step, {"other": 2})
    broken = deepcopy(first["checkpoint"])
    broken["state"]["counts"]["A"] = 2
    rehash(broken)
    refuse("restored conservation", TokenGame.restore, broken)
    broken = deepcopy(first["checkpoint"])
    broken["state"]["enabled"]["join"] = True
    rehash(broken)
    saved.write_text(json.dumps({"checkpoint": broken}))
    invoke(follow, saved, fail=True)
    duplicate = tmp / "duplicate.json"
    duplicate.write_text('{"requests":{"join":1,"join":2}}')
    saved.write_text(json.dumps(first))
    invoke(duplicate, saved, fail=True)
    bare = deepcopy(model)
    del bare["conserved"]
    assert TokenGame(bare).step(requests)["conserved"] == {}
    # Large multiplicities are accounted in aggregate without a per-copy expansion.
    limit = 2**31 - 1
    mint = {
        "stocks": {"T": {"capacity": 2**63 - 1}},
        "slots": 1,
        "order": ["mint"],
        "transitions": {"mint": {"consume": {}, "produce": {"T": limit}}},
    }
    trial = TokenGame(mint)
    assert len(trial.step({"mint": limit})["postings"]) == 1
    assert counts(trial) == {"T": limit * limit}
    trial.step({"mint": limit})
    prior = trial.snapshot()
    refuse("capacity exceeded", trial.prepare, {"mint": limit})
    assert prior == trial.snapshot()
    schema = {f"T{i}": {"capacity": 1000} for i in range(128)}
    rules = {f"r{i}": {"consume": {}, "produce": dict.fromkeys(schema, 1)} for i in range(65)}
    bounded = TokenGame(
        {"stocks": schema, "slots": 128, "order": list(rules), "transitions": rules}
    )
    refuse("ledger capacity", bounded.prepare, dict.fromkeys(rules, 1))
    assert counts(bounded) == {}
