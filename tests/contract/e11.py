"""Run real workers across a lost connection, generation replacement and duplicate delivery."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from distributed.protocol import PROFILES, describe, parse
from distributed.queue import initialize, transact
from distributed.worker import work

BIN = Path(sys.argv[1]).resolve()
BACKEND = sys.argv[2]
PROFILE = "apple" if BACKEND == "metal" else BACKEND


def cli(*args):
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "distributed", *map(str, args)], cwd=ROOT, timeout=45
        )
    )


def reject(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError("expected rejection")


def exercise(root):
    queue = root / "queue"
    cli("init", queue, PROFILE, "--ttl", 4)
    workers = {"first": BACKEND, "replacement": BACKEND}
    if PROFILE == "apple":
        workers["host"] = "cpu"
    for name, device in workers.items():
        descriptor = cli("describe", device, "--bin", BIN)
        path = root / (name + ".json")
        path.write_text(json.dumps(descriptor))
        cli("enroll", queue, name, path)

    def launch(name):
        return cli("work", queue, name, workers[name], "--bin", BIN, "--spool", root / name)

    # Kill the client at the actual finish RPC boundary, after durable local spooling.
    lost = subprocess.run(
        [sys.executable, __file__, BIN, BACKEND, "--disconnect", root], check=False, timeout=35
    )
    assert lost.returncode == -signal.SIGKILL
    old = next((root / "first").glob("*.json"))
    payload = parse(old.read_bytes())
    assert payload["steps"] == 48 and "error" not in payload
    snapshot = cli("report", queue)
    assert snapshot["attempts"][0]["state"] == "leased"
    if PROFILE == "apple":
        assert launch("host")["status"] == "accepted"
    deadline = snapshot["attempts"][0]["deadline"]
    time.sleep(max(0, (deadline - time.time_ns() // 1_000_000) / 1000) + 0.05)
    expired = cli("report", queue)
    assert expired["unreconciled"] == [payload["attempt"]]
    assert expired["trials"][0]["state"] == "retryable"
    assert launch("replacement")["status"] == "accepted"
    before = cli("report", queue)
    winner = before["trials"][0]["accepted"]
    assert winner and winner != payload["attempt"]
    bad = deepcopy(payload)
    bad["trace"]["counts"][0] = 0
    reject(transact, queue, "first", bad)
    bad = deepcopy(payload)
    bad["chunks"][next(iter(bad["chunks"]))] = "00"
    reject(transact, queue, "first", bad)
    reject(transact, queue, "replacement", payload)
    assert cli("submit", queue, "first", old) == "late"
    late = cli("report", queue)
    accepted = parse((root / "replacement" / (winner + ".json")).read_bytes())
    # Reconcile against both workers' saved deliveries, independently of
    # coordinator totals. A terminal report replaces the heartbeat baseline.
    prior = next(row for row in before["attempts"] if row["attempt"] == payload["attempt"])
    assert late["trials"] == before["trials"]
    for delivery, state in ((payload, "late"), (accepted, "accepted")):
        row = next(a for a in late["attempts"] if a["attempt"] == delivery["attempt"])
        assert row["state"] == state and row["run"] == prior["run"]
        assert row["steps"] == delivery["steps"] == 48
        assert row["elapsed_ms"] == delivery["elapsed_ms"]
    assert late["reported_steps"] == before["reported_steps"] + 48 - prior["steps"]
    assert (
        late["reported_ms"] == before["reported_ms"] + payload["elapsed_ms"] - prior["elapsed_ms"]
    )
    assert cli("submit", queue, "first", old) == "duplicate"
    duplicate = cli("report", queue)
    for field in ("reported_steps", "reported_ms", "attempts", "trials"):
        assert duplicate[field] == late[field]
    reject(transact, queue, "first", dict(payload, elapsed_ms=payload["elapsed_ms"] + 1))
    assert launch("replacement")["status"] == "accepted"
    if PROFILE == "apple":
        assert launch("host")["status"] == "accepted"
    assert launch("first")["status"] == "idle"
    final = cli("report", queue)
    n = 2 * len(PROFILES[PROFILE])
    assert final["trials"][0]["accepted"] == winner
    assert final["accepted"] == n and len(final["attempts"]) == n + 1
    assert final["reported_steps"] == 48 * (n + 1)
    assert final["reported_ms"] == sum(a["elapsed_ms"] for a in final["attempts"])
    assert final["complete"] and final["recovery_exercised"] and not final["mixed_evidence"]
    assert final["duplicates"] == 1 and final["chunks"] == 26 and not final["unreconciled"]
    assert final["attempts"][0]["state"] == "late"
    assert [
        a["generation"] for a in final["attempts"] if a["run"] == final["attempts"][0]["run"]
    ] == [1, 2]
    assert len({r["accepted"] for r in final["trials"]}) == n
    assert cli("report", queue) == final
    (root / "receipt.json").write_text(json.dumps(final, sort_keys=True, indent=2) + "\n")


def negatives(root):
    queue = root / "limits"
    initialize(queue, PROFILE, 2)
    desc = describe(BIN, BACKEND, 64)
    enroll = {"op": "enroll", "descriptor": desc}
    reject(transact, queue, "a", enroll)
    for invalid in (dict(desc, slots=0), dict(desc, memory_mib=63), dict(desc, profile="stale")):
        reject(transact, queue, "a", dict(enroll, descriptor=invalid), admin=True)
    transact(queue, "a", enroll, admin=True)
    pull = {"op": "pull", "descriptor": desc}
    reject(transact, queue, "b", pull)
    reject(transact, queue, "a", dict(pull, descriptor=dict(desc, binary="0" * 64)))
    with ThreadPoolExecutor(2) as pool:
        leases = list(pool.map(lambda _: transact(queue, "a", pull), range(2)))
    assert leases.count(None) == 1
    lease = next(l for l in leases if l)
    bad = deepcopy(lease)
    bad["job"]["stop"] = 49
    reject(work, BIN, BACKEND, 64, "a", root / "bad", lambda _: bad)
    key = lease["job"]["attempt_id"]
    beat = {"op": "heartbeat", "attempt": key, "elapsed_ms": 90, "steps": 4}
    t = transact(queue)["attempts"][0]["deadline"]
    with patch("distributed.queue.time.time_ns", return_value=(t - 100) * 1_000_000):
        assert transact(queue, "a", beat) == "renewed"
        reject(transact, queue, "a", dict(beat, steps=0))
    with patch("distributed.queue.time.time_ns", return_value=(t + 100) * 1_000_000):
        assert transact(queue, "a", pull) is None
    with patch("distributed.queue.time.time_ns", return_value=(t + 1900) * 1_000_000):
        second = transact(queue, "a", pull)
        assert second["generation"] == 2
        failure = {
            "op": "finish",
            "attempt": second["job"]["attempt_id"],
            "error": "crash",
            "elapsed_ms": 10,
            "steps": 0,
        }
        assert transact(queue, "a", failure) == "failed"
        assert transact(queue, "a", pull)["scene"] == "wall"
        report = transact(queue)
        assert report["trials"][0]["state"] == "exhausted"
        assert (
            report["reported_ms"] == 100
            and report["reported_steps"] == 4
            and key in report["unreconciled"]
        )
    with sqlite3.connect(queue / "queue.sqlite") as db:
        db.execute("DELETE FROM events WHERE seq=(SELECT max(seq) FROM events)")
    reject(transact, queue)
    mixed = root / "mixed"
    initialize(mixed, "mixed", 60)
    assert len(transact(mixed)["trials"]) == 6 and not transact(mixed)["mixed_evidence"]
    reject(
        transact, mixed, "invalid", dict(enroll, descriptor=dict(desc, backend="cpu")), admin=True
    )


if __name__ == "__main__":
    if sys.argv[3:4] == ["--disconnect"]:
        from distributed.worker import contact

        root = Path(sys.argv[4])

        def send(msg):
            if msg["op"] == "finish":
                os.kill(os.getpid(), signal.SIGKILL)
            return contact(str(root / "queue"), "first", msg)

        work(BIN, BACKEND, 64, "first", root / "first", send)
        raise AssertionError("missed disconnect")
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "acceptance" if len(sys.argv) == 3 else Path(sys.argv[3]).resolve()
        exercise(root)
        negatives(Path(tmp))
