"""E07 acceptance, interruption and negative controls."""

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from discovery import e07
from discovery.model import CFG, TYPE, endpoints, observe, propose, richness, selections


def interrupt(n):
    if n == CFG["per_policy"] + CFG["interrupt_after_random"]:
        os.kill(os.getpid(), signal.SIGKILL)


def fixtures(worker):
    plan = propose()
    rules = [p["item"] for p in plan["proposals"]]
    assert len(set(rules)) == 64 and rules[0] == 24697
    assert all(sum(bytes.fromhex(x)) == 64 for x in plan["starts"].values())
    assert set(CFG["discovery_seeds"]).isdisjoint(CFG["validation_seeds"])
    tied = list(selections(dict.fromkeys(rules, 0)))
    assert [p["rule"] for p in tied[:8]] == rules[:8]
    assert len({p["rule"] for p in tied}) == 16
    assert len(set(TYPE)) == 51 and TYPE[1] == TYPE[128] != TYPE[2]
    assert richness({1: 11}) == 0 and richness({1: 12, 2: 1}) == 1923076
    h = [{} for _ in range(25)]
    for t in (9, 10, 11):
        h[t] = {1: 1, 2: 1}
    h[23], h[24] = {3: 1}, {4: 1}
    assert endpoints(h, [2]) == {"survived": True, "retained": [1], "pending": [3, 4]}
    grid = bytes(i in (15, 0, 1) for i in range(256))
    blinker = bytes(i in (240, 0, 16) for i in range(256))
    assert subprocess.check_output([worker, "8", "12", "2"], input=grid) == grid + blinker + grid
    try:
        observe(3 * 512 + 12, [grid, grid])
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a wrong transition")


def acceptance(worker, root):
    full, resumed = root / "full", root / "resumed"
    expected = e07.run(full, "run", worker)
    assert expected["counts"] == {"complete": 432, "failed": 0, "blocked": 0, "unstarted": 0}
    assert expected["completed_updates"] == 6016
    assert len(expected["by_rule"]) == 16
    assert (
        expected["policy_sha256"]
        == "8e8bc9121b9955c0164b8038afe01d1677529a2f99d47ffbcadb402252664ead"
    )
    for group in expected["by_policy"].values():
        assert group["control"] == group["parent"]
        assert group["paired"]["available"] == group["parent"]["available"] == 40
    killed = subprocess.run([sys.executable, __file__, "--kill", worker, resumed], check=False)
    assert killed.returncode == -signal.SIGKILL
    with sqlite3.connect(resumed / "archive.sqlite") as db:
        assert dict(db.execute("SELECT kind,count(*) FROM events GROUP BY kind")) == {
            "plan": 1,
            "start": 192,
            "result": 192,
            "pick": 12,
        }
    with patch.object(e07, "evaluate", wraps=e07.evaluate) as launches:
        assert e07.run(resumed, "resume", worker) == expected
        assert launches.call_count == 240
    assert (full / "policy.json").read_bytes() == (resumed / "policy.json").read_bytes()
    assert e07.run(resumed, "verify") == expected
    receipt = {k: v for k, v in expected.items() if k != "by_rule"}
    receipt.update(
        interruption="SIGKILL after pick 12",
        resumed_launches=240,
        identical_policy=True,
        identical_archive_chain=True,
    )
    (root / "acceptance.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")


def negative(worker, root, tmp):
    bad = tmp / "bad"
    shutil.copytree(root / "full", bad)
    with sqlite3.connect(bad / "archive.sqlite") as db:
        db.execute("UPDATE events SET payload='{}' WHERE kind='pick'")
    try:
        e07.run(bad, "verify")
    except ValueError as exc:
        assert "pick receipt" in str(exc)
    else:
        raise AssertionError("accepted a changed draw")

    with patch.object(e07, "evaluate", return_value={"reason": "timeout"}) as launches:
        report = e07.run(tmp / "timeouts", "run", worker)
        assert report["counts"]["unstarted"] == 240 and report["counts"]["failed"] == 192
        assert not report["picks"]
        assert e07.run(tmp / "timeouts", "resume", worker) == report
        assert launches.call_count == 192

    # A committed start with no result consumes its attempt.
    with (
        e07.open_archive(tmp / "blocked", "run") as archive,
        patch.object(e07, "evaluate", side_effect=InterruptedError),
    ):
        try:
            e07.trial(archive, worker, "parent", 0, 201, bytes(256))
        except InterruptedError:
            pass
    with (
        e07.open_archive(tmp / "blocked", "resume") as archive,
        patch.object(e07, "evaluate", return_value={"reason": "timeout"}) as launches,
    ):
        parent, _ = e07.trial(archive, worker, "parent", 0, 201, bytes(256))
        for role in ("control", "perturbation"):
            result, _ = e07.trial(archive, worker, role, 0, 201, None, parent)
            assert result["status"] == "blocked"
        assert launches.call_count == 0 and parent["reason"] == "interrupted after start"


if __name__ == "__main__":
    if sys.argv[1] == "--kill":
        e07.run(Path(sys.argv[3]), "run", Path(sys.argv[2]), interrupt)
        raise AssertionError("missed interruption")
    worker = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as tmp:
        root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tmp) / "acceptance"
        fixtures(worker)
        acceptance(worker, root)
        negative(worker, root, Path(tmp))
