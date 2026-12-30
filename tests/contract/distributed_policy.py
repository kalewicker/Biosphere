"""Installed DIS10. Real workers, reordered barriers, duplicate RPCs and lost acknowledgements."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected rejection")


def modules(prefix):
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))


if sys.argv[1] == "crash":
    prefix, queue, worker, receipt, mode = sys.argv[2:]
    modules(Path(prefix))
    from distributed.queue import transact

    def kill():
        os.kill(os.getpid(), signal.SIGKILL)

    if mode == "before":
        # The decision has been inserted, but this event has not committed.
        original = sqlite3.connect

        def connect(*args, **kwargs):
            db = original(*args, **kwargs)
            db.execute(
                "CREATE TEMP TRIGGER interrupt BEFORE INSERT ON events BEGIN SELECT crash(); END"
            )
            db.create_function("crash", 0, kill)
            return db

        sqlite3.connect = connect
    assert transact(Path(queue), worker, json.loads(Path(receipt).read_bytes())) == "accepted"
    assert mode == "after"
    kill()


with TemporaryDirectory() as folder:
    root = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    modules(root)
    from distributed.protocol import describe, digest, parse
    from distributed.queue import initialize, transact
    from distributed.worker import work

    binary = root / "bin"
    desc = describe(binary, "cpu", 64)
    pull = {"op": "pull", "descriptor": desc}

    def start(name):
        q = root / name
        initialize(q, "cpu", 60, policy=True)
        for worker in ("a", "b", "c"):
            transact(q, worker, {"op": "enroll", "descriptor": desc}, admin=True)
        report = transact(q)
        assert report["cohort"] == report["config"]["policy"]["initial"] and not report["decisions"]
        return q

    def hold(q, worker):
        response = work(
            binary, "cpu", 64, worker, q / worker, lambda msg: transact(q, worker, msg), True
        )
        path = Path(response["receipt"])
        msg = parse(path.read_bytes())
        assert response["status"] == "held" and "error" not in msg
        return path, msg

    def concurrent(q, worker, msg):
        with ThreadPoolExecutor(3) as pool:
            responses = list(pool.map(lambda _: transact(q, worker, msg), range(3)))
        assert sorted(responses) == ["accepted", "duplicate", "duplicate"]

    def exercise(label, reverse=False, crash=False):
        if crash:
            with patch(
                "distributed.queue.time.time_ns", return_value=time.time_ns() - 120_000_000_000
            ):
                q = start(label)
                _, late = hold(q, "c")
        else:
            q = start(label)
        for stage in range(2):
            jobs = [(w, *hold(q, w)) for w in ("a", "b")]
            if reverse:
                jobs.reverse()
            before = transact(q)
            assert len(before["decisions"]) == stage and transact(q, "c", pull) is None
            w, _, msg = jobs[0]
            concurrent(q, w, msg)
            partial = transact(q)
            assert len(partial["decisions"]) == stage
            w, path, msg = jobs[1]
            if crash and stage == 0:
                for mode in ("before", "after"):
                    proc = subprocess.run(
                        [sys.executable, "-I", "-B", __file__, "crash", root, q, w, path, mode],
                        check=False,
                        timeout=15,
                    )
                    assert proc.returncode == -signal.SIGKILL
                    if mode == "before":
                        assert transact(q) == partial
                assert transact(q, w, msg) == "duplicate"
            else:
                concurrent(q, w, msg)
            frozen = transact(q)
            assert len(frozen["decisions"]) == stage + 1
            decision = frozen["decisions"][stage]
            body = decision["body"]
            assert digest(body) == decision["id"]
            assert body["action"] == ("stop" if stage else "reflect")
            assert body["winner"] == ("torus-x" if stage else "torus")
            assert body["totals"] == (
                {"torus-x": 5, "torus-y": 5} if stage else {"torus": 5, "wall": 4}
            )
            assert [e["candidate"] for e in body["evidence"]] == sorted(
                p["id"] for p in before["cohort"]
            )
            assert decision["children"] == frozen["cohort"]
            assert len(decision["children"]) == (0 if stage else 2)
            assert all(c["decision"] == decision["id"] for c in decision["children"])
            if stage:
                first = frozen["decisions"][0]
                assert body["previous"] == first["id"]
                for actor, file, _ in jobs:
                    lease = parse(file.with_suffix(".lease").read_bytes())
                    assert (lease["decision"], lease["child"]) in [
                        (first["id"], c["id"]) for c in first["children"]
                    ]
                    bad = deepcopy(lease)
                    bad["child"] = "0" * 64
                    reject(work, binary, "cpu", 64, actor, q / "forged", lambda _, bad=bad: bad)
            if crash and stage == 0:
                assert transact(q, "c", late) == "late"
                assert transact(q, "c", late) == "duplicate"
                assert transact(q)["decisions"] == frozen["decisions"]
                reject(transact, q, "c", dict(late, elapsed_ms=late["elapsed_ms"] + 1))
            reject(transact, q, w, dict(msg, elapsed_ms=msg["elapsed_ms"] + 1))
        assert transact(q, "a", pull) is None
        final = transact(q)
        assert final["accepted"] == 4 and final["complete"] and not final["cohort"]
        assert final["reported_steps"] == 48 * (4 + int(crash))
        assert final["duplicates"] == 8
        assert len(final["decisions"]) == 2 and final == transact(q)
        for d in final["decisions"]:
            for binding in d["bindings"]:
                (a,) = [r for r in final["attempts"] if r["attempt"] == binding["attempt"]]
                assert a["state"] == "accepted" and binding["receipt"] == a["receipt"]
        with closing(sqlite3.connect(q / "queue.sqlite")) as db, db:
            assert db.execute("SELECT count(*) FROM decisions").fetchone() == (2,)
            db.execute("DELETE FROM decisions WHERE cohort=0")
        reject(transact, q)
        return [(d["id"], d["body"], d["children"]) for d in final["decisions"]]

    baseline = exercise("normal")
    assert exercise("reverse", True) == baseline
    assert exercise("restart", True, True) == baseline

    q = start("exhaust")
    # One validated sibling and a failed attempt followed by a silent lease expiry.
    first = transact(q, "a", pull)
    assert (
        transact(
            q,
            "a",
            {
                "op": "finish",
                "attempt": first["job"]["attempt_id"],
                "steps": 2,
                "elapsed_ms": 10,
                "error": "stopped",
            },
        )
        == "failed"
    )
    _, lost = hold(q, "a")
    _, ok = hold(q, "b")
    assert transact(q, "b", ok) == "accepted"
    assert not transact(q)["decisions"]
    with patch("distributed.queue.time.time_ns", return_value=time.time_ns() + 120_000_000_000):
        terminal = transact(q)
        (decision,) = terminal["decisions"]
        assert decision["body"]["action"] == "abstain" and not decision["children"]
        assert transact(q) == terminal and transact(q, "a", lost) == "late"
        assert transact(q)["decisions"] == [decision] and transact(q, "c", pull) is None
