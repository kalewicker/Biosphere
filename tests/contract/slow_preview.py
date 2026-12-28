"""REN01 — Hold the first actual Life preview until the producer exits."""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/viewer"))
from preview import PreviewRing
from view import decode

cli = Path(sys.argv[1])
recipe = ROOT / "examples/life.yaml"


def compare(root):
    report = json.loads((root / "reports/summary.json").read_bytes())
    assert report["completed"] == 2
    result = {}
    for trace, run in zip(report["life"], report["runs"], strict=True):
        assert len(trace["counts"]) == 49 and len(trace["frames"]) == 13
        folder = root / "runs" / run["run_id"] / "attempts/1/output"
        states = {}
        for t in trace["frames"]:
            digest = hashlib.sha256((folder / f"{t}.life").read_bytes()).hexdigest()
            assert digest == trace["sha256"][str(t)]
            states[str(t)] = digest
        result[run["treatment"]] = (trace["counts"], states)
    return result


def await_path(path, deadline):
    while not path.is_file():
        assert time.monotonic() < deadline, path
        time.sleep(0.001)
    return path.read_bytes()


with TemporaryDirectory() as temp:
    headless = Path(temp) / "headless"
    attached = Path(temp) / "slow"
    subprocess.run(
        [cli, "run", recipe, headless], check=True, stdout=subprocess.DEVNULL, timeout=30
    )
    expected = compare(headless)
    ring = PreviewRing()
    with subprocess.Popen([cli, "run", recipe, attached], stdout=subprocess.DEVNULL) as worker:
        deadline = time.monotonic() + 30
        lock = json.loads(await_path(attached / "study.lock.json", deadline))
        for job in lock["jobs"]:
            folder = attached / "runs" / job["run_id"] / "attempts/1/output"
            for tick in range(0, 49, 4):
                raw = await_path(folder / f"{tick}.life", deadline)
                assert hashlib.sha256(raw).hexdigest() == expected[job["treatment"]][1][str(tick)]
                assert ring.publish(raw)
                if ring.offered == 1:
                    held = ring.acquire()
                    first = raw
                    assert worker.poll() is None, "no overlap between held preview and campaign"
        assert worker.wait(timeout=30) == 0
    ring.close()
    assert ring.read(held) == first and decode(first, "life", 0)["width"] == 11
    ring.release(held)
    latest = ring.acquire()
    assert latest.generation == 26 and ring.read(latest) == raw
    ring.release(latest)
    assert ring.acquire() is None
    assert (ring.offered, ring.consumed, ring.dropped) == (26, 2, 24)
    assert compare(attached) == expected
    print(
        json.dumps(
            {
                "offered": ring.offered,
                "consumed": ring.consumed,
                "dropped": ring.dropped,
                "identical_samples": 98,
                "identical_frames": 26,
            }
        )
    )
