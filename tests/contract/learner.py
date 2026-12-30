"""Installed alternative learner, capability rejection and exact reset replay."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, "project", *args], capture_output=True, timeout=45, check=False)
    assert p.returncode == code, (args, p.stderr, p.stdout[-400:])
    return json.loads(p.stdout) if code != 2 else p.stderr.decode()


def reject(config, old, new, reason):
    source = config["source"].replace(old, new)
    assert source != config["source"]
    info = dict(config["provider"], sha256=hashlib.sha256(source.encode()).hexdigest())
    try:
        run(dict(config, source=source, provider=info))
    except ValueError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(reason)


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    share = tmp / "share/biosphere"
    sys.path.insert(0, str(share / "project-runtime"))
    from runtime.learner import run
    from runtime.publication import publish_report

    directory = share / "sdk-templates"
    study = directory / "learning-project.json"
    model = directory / "reservoir"
    source = model / "model.py"
    manifest = model / "manifest.json"
    (info,) = call("discover", model, "--kind", "learner", "--capability", "local_learning")
    assert info["unsupported"] == ["gradients", "optimizer_state"]
    assert call("discover", model, "--capability", "gradients") == []
    plan = call("plan", study)["tasks"][0]
    assert plan["learner"] == info and "input" not in plan
    bad = json.loads(study.read_text())
    bad["tasks"][0]["provider"]["capabilities"].append("gradients")
    invalid = directory / "bad.json"
    invalid.write_text(json.dumps(bad))
    assert "unsupported learner capability: gradients" in call("plan", invalid, code=2)
    root = tmp / "project"
    call("submit", root, study)
    config = {
        "provider": info,
        "protocol": json.loads((model / "study.json").read_bytes()),
        "source": source.read_text(),
    }
    source.write_text("raise RuntimeError()")
    assert call("plan", study)["tasks"][0]["experiment"] != plan["experiment"]
    descriptor = json.loads(manifest.read_bytes())
    descriptor["reset"]["founder"]["learned"] = "keep"
    manifest.write_text(json.dumps(descriptor))
    assert "reset contract" in call("plan", study, code=2)
    attempt = call("run", root)["tasks"]["adaptive/echo"]["attempts"][0]
    assert attempt["counts"] == {"reset verified": 2}
    call("reindex", root)
    offline = tmp / "offline"
    call("export", root, offline)
    result = call("history", offline, "adaptive/echo")["attempts"][0]["report"]
    assert result == run(config)
    assert result["checkpoint"] == 3
    episode = result["resets"]["episode"]
    founder = result["resets"]["founder"]
    assert founder["after"] == result["initial"]
    assert episode["after"] == dict(result["initial"], learned=[0, 2])
    assert [p for _, p in episode["probes"]] == [1, -1, 1, 1]
    assert [p for _, p in founder["probes"]] == [1, 1, 1, 1]
    reject(config, "return fresh", "return state", "incorrect episode reset")
    reject(config, 'if policy == "episode":', "if policy:", "incorrect founder reset")
    reject(
        config,
        "previous = state",
        'state["development"][0][0] = 1\n    previous = state',
        "changed frozen development",
    )
    reject(
        config,
        "weights = state",
        'if feedback is None: state["learned"][0] += 1\n    weights = state',
        "learning during frozen probe",
    )
    reject(
        config,
        "return state, prediction",
        'global count\n    count = globals().get("count",0)+1\n    return state, 1 if count == 1 else -1',
        "checkpoint divergence",
    )
    output = tmp / "resume"
    output.mkdir()
    (output / "report.pending").write_text("partial")
    publish_report("resume", output, result, "Learner")
    (output / "report.json").write_text("{}")
    try:
        publish_report("verify", output, result, "Learner")
    except ValueError as error:
        assert "replay mismatch" in str(error)
    else:
        raise AssertionError("accepted altered reset report")
