"""DIS11 admission, stop, stale overlap and exact delivery accounting."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def cli(*args):
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-B", "-m", "distributed", *args], cwd=runtime, timeout=15
        )
    )


def enrolled(label, **options):
    q = root / label
    initialize(q, "cpu", 2, policy=True, **options)
    for actor in ("a", "b"):
        transact(q, actor, {"op": "enroll", "descriptor": descriptor}, admin=True)
    return q


def tick(ms):
    return patch("distributed.queue.time.time_ns", return_value=ms * 1000000)


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    runtime = root / "share/biosphere/project-runtime"
    sys.path.insert(0, str(runtime))
    from distributed.budget import BOUND
    from distributed.protocol import describe, encode
    from distributed.queue import initialize, transact
    from distributed.worker import work

    binary = root / "bin"
    descriptor = describe(binary, "cpu", 64)
    pull = {"op": "pull", "descriptor": descriptor}
    for unit, bound in BOUND.items():
        q = enrolled(unit, limits={unit: bound - 1})
        assert transact(q, "a", pull) is None
        assert transact(q)["budget"]["insufficient"] == [unit]

    q = enrolled("lost", limits={"steps": 48})
    lease = transact(q, "a", pull)
    key = lease["job"]["attempt_id"]
    beat = {"op": "heartbeat", "attempt": key, "elapsed_ms": 800, "steps": 12}
    assert transact(q, "a", beat) == "renewed"
    report = transact(q)
    with tick(report["attempts"][0]["deadline"]):
        assert transact(q, "b", pull) is None
        costs = transact(q)["budget"]
        assert costs["spent"]["steps"] == 12 and costs["held"]["steps"] == 36
        assert costs["held"]["worker_ms"] == 29200
        assert transact(q, "a", dict(beat, op="finish", error="lost")) == "late"
        assert transact(q)["budget"]["available"]["steps"] == 36
        assert transact(q, "b", pull) is None

    # A held real upload and an overlapping replacement occupy two reservations.
    q = enrolled("overlap", limits={"steps": 96})
    response = work(binary, "cpu", 64, "a", q / "spool", lambda m: transact(q, "a", m), True)
    delivery = json.loads(Path(response["receipt"]).read_bytes())
    deadline = transact(q)["attempts"][0]["deadline"]
    with tick(deadline):
        new = transact(q, "b", pull)
        assert new["generation"] == 2
        second = new["job"]["attempt_id"]
        assert transact(q)["budget"]["held"]["steps"] == 96
        assert transact(q, "b", dict(beat, attempt=second)) == "renewed"
        assert transact(q, "a", delivery) == "late"
        spent = transact(q)["budget"]["spent"]
        assert spent["worker_ms"] == 800 + delivery["elapsed_ms"] and spent["steps"] == 60
        assert spent["checkpoint_bytes"] == sum(
            len(bytes.fromhex(x)) for x in delivery["chunks"].values()
        )
        assert transact(q, "a", delivery) == "duplicate"
        duplicate = transact(q)["budget"]["spent"]
        assert duplicate == dict(
            spent,
            transfer_bytes=spent["transfer_bytes"]
            + len(encode(delivery))
            + len(encode("duplicate")),
        )

    q = enrolled("operator")
    response = work(binary, "cpu", 64, "a", q / "spool", lambda m: transact(q, "a", m), True)
    delivery = json.loads(Path(response["receipt"]).read_bytes())
    try:
        transact(q, "b", {"op": "stop"})
    except ValueError:
        pass
    else:
        raise AssertionError("worker stopped campaign")
    before = transact(q)["budget"]
    stopped = cli("stop", q)
    marker = stopped["budget"]["stopped"]
    assert marker["reason"] == "operator" and stopped["budget"] == dict(before, stopped=marker)
    assert cli("report", q) == stopped
    assert transact(q, "b", pull) is None
    assert transact(q, "a", delivery) == "late"
    final = cli("report", q)
    assert not final["decisions"] and not final["accepted"] and not final["unreconciled"]
    assert final["budget"]["spent"]["steps"] == 48 and not any(final["budget"]["held"].values())

    # Stop between a committed selection and the first child launch.
    q = enrolled("freeze")
    for worker in ("a", "b"):
        assert (
            work(
                binary,
                "cpu",
                64,
                worker,
                q / "spool",
                lambda m, actor=worker: transact(q, actor, m),
            )["status"]
            == "accepted"
        )
    frozen = transact(q)
    assert len(frozen["decisions"]) == 1 and len(frozen["cohort"]) == 2
    assert cli("stop", q)["decisions"] == frozen["decisions"]
    assert transact(q, "a", pull) is None
    assert transact(q)["budget"]["spent"] == frozen["budget"]["spent"]

    q = enrolled("launch")

    def interrupt(msg):
        response = transact(q, "a", msg)
        if msg["op"] == "pull":
            transact(q, msg={"op": "stop"}, admin=True)
        return response

    assert work(binary, "cpu", 64, "a", q / "spool", interrupt)["status"] == "late"
    final = transact(q)
    assert not final["unreconciled"] and final["budget"]["spent"]["worker_ms"] == 0
    assert final["attempts"][0]["error"] == "expired before launch"

    q = root / "clock"
    config = cli("init", q, "cpu", "--wall-seconds", "30", "--worker-ms", "60000")
    assert config["budget"]["limits"]["worker_ms"] == 60000
    transact(q, "a", {"op": "enroll", "descriptor": descriptor}, admin=True)
    lease = transact(q, "a", pull)
    with tick(config["budget"]["deadline_ms"]):
        final = transact(q)
        assert final["budget"]["stopped"]["reason"] == "deadline"
        assert transact(q) == final
        assert transact(q, "a", dict(beat, attempt=lease["job"]["attempt_id"])) == "expired"
        assert transact(q, "a", pull) is None
