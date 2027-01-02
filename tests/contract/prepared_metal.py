"""One-shot preflight ownership, campaign lease transfer and cancellation on macOS."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

BIN = Path(sys.argv[1]).resolve().parent
EX = Path(__file__).resolve().parents[2] / "examples"


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("worker deadline expired")
        time.sleep(0.02)


def exited(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    cli = root / "biosphere"
    shutil.copy2(BIN / "biosphere", cli)
    recipe = root / "field.yaml"
    source = (EX / "gray-scott.yaml").read_text().replace("backend: cpu", "backend: metal")
    recipe.write_text(source)
    worker = root / "biosphere-field-metal"
    shutil.copy2(BIN / "biosphere-field", root)
    marker = root / "active"
    pidfile = root / "worker.pid"
    # An isolated protocol double waits after the handoff. No simulated
    # result can be accepted. Long waits have an independent safety bound.
    worker.write_text(
        f"#!{sys.executable}\n"
        + r"""
import array, json, os, socket, sys, time
from pathlib import Path
here = Path(__file__).parent
assert sys.argv[1] == "--prepare"
os.setpgid(0, 0)
(here / "worker.pid").write_text(str(os.getpid()))
print(json.dumps({"backend":"metal", "device":"protocol fixture",
    "probe_ns":10**15, "operations":["field.gray_scott.step.v1","readback"]}))
print("READY", flush=True)
channel = socket.socket(fileno=1)
data, control, _, _ = channel.recvmsg(4096, socket.CMSG_SPACE(4))
assert data.endswith(b"\0")
folder = Path(os.fsdecode(data[:-1]))
assert (folder / "input.json").exists() and (folder / "execution.json").exists()
fd = array.array("i", control[0][2])[0]
assert os.path.samestat(os.fstat(fd), os.stat(folder.parents[3] / ".lease"))
(here / "active").touch()
for _ in range(1500):
    if (here / "release").exists():
        break
    time.sleep(0.02)
"""
    )
    worker.chmod(0o755)

    def run(destination, expected):
        pidfile.unlink(missing_ok=True)
        p = subprocess.run(
            [cli, "run", recipe, destination], capture_output=True, check=False, timeout=20
        )
        assert p.returncode == expected, (p.returncode, p.stderr)
        assert exited(int(pidfile.read_text()))

    # Admission failure and an unselected automatic candidate both reap
    # the idle process without sending a campaign path.
    run(root, 2)
    assert not marker.exists()
    recipe.write_text(
        source.replace("placement: require", "placement: auto\n  alternatives: [cpu]")
    )
    auto = root / "auto"
    run(auto, 0)
    assert not marker.exists()
    assert json.loads((auto / "reports/summary.json").read_bytes())["backend"] == "cpu"

    recipe.write_text(source.replace("wall_seconds: 30", "wall_seconds: 1"))
    timed = root / "timed"
    run(timed, 1)
    assert marker.exists()
    assert (
        json.loads((timed / "reports/summary.json").read_bytes())["attempts"][0]["reason"]
        == "timeout"
    )
    marker.unlink()

    # Abrupt coordinator loss must not release the campaign lease while
    # the worker can still write. Verify the lock independently via flock.
    recipe.write_text(source)
    lost = root / "lost"
    parent = subprocess.Popen([cli, "run", recipe, lost])
    try:
        wait_for(marker.exists)
        parent.kill()
        parent.wait(timeout=5)
        with (lost / ".lease").open("r+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise AssertionError("orphan lost campaign lease")
        p = subprocess.run([cli, "reindex", lost], capture_output=True, check=False, timeout=5)
        assert p.returncode == 2 and b"campaign busy" in p.stderr
    finally:
        (root / "release").touch()
        if parent.poll() is None:
            parent.kill()
            parent.wait(timeout=5)
    wait_for(lambda: exited(int(pidfile.read_text())))
    p = subprocess.run([cli, "reindex", lost], capture_output=True, check=False, timeout=5)
    assert p.returncode == 1 and not p.stderr, p.stderr

# Real probes exercise one-shot consumption. Subsequent Life treatments
# launch independently. Planning must still work without a prepared socket.
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    cli = BIN / "biosphere"
    for name in ("life", "gray-scott", "hypergraph", "growth"):
        recipe = root / (name + ".yaml")
        text = (EX / recipe.name).read_text().replace("backend: cpu", "backend: metal")
        recipe.write_text(text)
        pin = json.loads(subprocess.check_output([cli, "plan", recipe], timeout=20))["placement"]
        target = root / name
        result = subprocess.run(
            [cli, "run", recipe, target, "--placement-lock", json.dumps(pin)],
            capture_output=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == int(name == "growth"), (name, result.stderr)
        report = json.loads((target / "reports/summary.json").read_bytes())
        assert report["placement"] == pin
        used = []
        for attempt in report["attempts"]:
            path = target / attempt["path"]
            assert (path / "logs/stdout.log").read_bytes() == b""
            used.append(json.loads((path / "execution.json").read_bytes()).get("prepared_worker"))
        assert used == (["metal.v1", None] if name == "life" else ["metal.v1"]), used
        if name == "gray-scott":
            child = root / "restored"
            subprocess.run([cli, "restore", target, "8", child], check=True, timeout=30)
            start = next(child.glob("runs/*/attempts/1/execution.json"))
            assert json.loads(start.read_bytes())["prepared_worker"] == "metal.v1"
