"""BS-008 adapter checks. Pass a second executable argument for live regression."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples/acceptance/BS008"
ADAPTER = ROOT / "engines/external/adapters/minimal_universe.py"
CLI = Path(sys.argv[1]).resolve()
EXPECTED = json.loads((EXAMPLE / "expected.json").read_bytes())
STUDY = (EXAMPLE / "study.yaml").read_text()
ORIGINAL = STUDY.split("simulator_sha256: ")[1].splitlines()[0]


def trial(name, binary, error=None, study=STUDY, bind=True):
    campaign = tmp / name
    recipe = tmp / (name + ".yaml")
    if bind:
        study = study.replace(ORIGINAL, hashlib.sha256(binary.read_bytes()).hexdigest())
    recipe.write_text(study)
    env = dict(os.environ, BIOSPHERE_MSRU=str(binary))
    result = subprocess.run([CLI, "run", recipe, campaign, "--engine", ADAPTER],
                            env=env, timeout=10)
    assert result.returncode == int(error is not None)
    report = campaign / "reports/summary.md"
    summary = json.loads(report.with_suffix(".json").read_bytes())
    attempt, = summary["attempts"]
    directory = campaign / attempt["path"]
    if error:
        assert not attempt["selected"] and summary["failed"] == 1
        assert error in (directory / "logs/stderr.log").read_text()
        assert "value" not in summary["runs"][0]
        return
    assert attempt["selected"] and attempt["value"] == 25
    output = directory / "output"
    assert (output / "feedback.txt").read_bytes() == (EXAMPLE / "feedback.txt").read_bytes()
    evidence = output / "evidence.json"
    assert json.loads(evidence.read_bytes()) == EXPECTED
    assert hashlib.sha256(evidence.read_bytes()).hexdigest() == attempt["evidence_sha256"]
    assert "output/evidence.json" in report.read_text()
    subprocess.run([CLI, "reindex", campaign], check=True)
    evidence.write_bytes(evidence.read_bytes() + b" ")
    check = subprocess.run([CLI, "report", campaign], capture_output=True)
    assert check.returncode == 2 and b"corrupt attempt evidence" in check.stderr


if not __debug__:
    raise RuntimeError("run with assertions enabled")
with tempfile.TemporaryDirectory() as workspace:
    tmp = Path(workspace)
    if len(sys.argv) > 2:
        trial("live", Path(sys.argv[2]).resolve())
    else:
        # Exercise the adapter without installing or simulating the upstream kernel.
        stub = tmp / "recorded graph"
        stub.write_text("#!/bin/sh\n[ \"$1\" = graph ] && [ -f \"$2\" ] || exit 8\n"
                        "cat <<'END'\n" + json.dumps(EXPECTED) + "\nEND\n")
        stub.chmod(0o755)
        trial("recorded", stub)
        trial("digest", stub, "digest differs", bind=False)
        trial("seed", stub, "seed 20261024", STUDY.replace("[20261024]", "[17]"))
        altered = json.loads(json.dumps(EXPECTED))
        altered["events"][2][1] += 1
        stub.write_text(stub.read_text().replace(json.dumps(EXPECTED), json.dumps(altered)))
        trial("altered", stub, "full graph differs")
        stub.write_text("#!/bin/sh\nexit 7\n")
        trial("exit", stub, "msru graph failed")
