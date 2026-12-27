"""Reconcile a deferred native index without repeating either a success or a failure."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BIN = Path(sys.argv[1]).resolve()
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def call(*args, code=0):
    p = subprocess.run(
        [cli, "project", *args], capture_output=True, text=True, check=False, timeout=30
    )
    assert p.returncode == code, (args, p.stderr[-500:], p.stdout[-500:])
    return p.stderr if code == 2 else json.loads(p.stdout)


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    cli = folder / "biosphere"
    shutil.copy2(BIN / "biosphere", cli)
    shutil.copytree(BIN / "project-runtime", folder / "project-runtime")
    worker = folder / "biosphere-hypergraph"
    recipe = folder / "growth.yaml"
    recipe.write_text((EXAMPLES / recipe.name).read_text().replace("edge_cap: 20", "edge_cap: 40"))
    manifest = folder / "project.json"
    doc = json.loads((EXAMPLES / manifest.name).read_text())
    doc["tasks"] = [
        {"id": "parent", "kind": "study", "recipe": recipe.name},
        {"id": "child", "kind": "restore", "source": "parent", "step": "latest"},
    ]
    manifest.write_text(json.dumps(doc))
    for fail in (False, True):
        root = folder / ("failed" if fail else "completed")
        # Block only the derived database of the first campaign. Keep the
        # actual native worker, journal and coordinator for both paths.
        worker.write_text(f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
worker = {str(BIN / worker.name)!r}
if sys.argv[1] != "--preflight":
    path = Path(sys.argv[1])
    if "restore" not in json.loads(path.read_bytes()):
        (path.parents[4] / "catalog.sqlite").mkdir()
        if {fail}:
            os.environ.update(SYS15_FAULT="file_limit", SYS15_CONTROL={str(folder)!r})
            worker = {str(BIN / "resource-writer-cpu")!r}
os.execv(worker, [worker, *sys.argv[1:]])
""")
        worker.chmod(0o755)
        call("submit", root, manifest)
        assert "project resume" in call("run", root, code=2)
        tasks = call("status", root)["tasks"]
        parent = tasks["mixed/parent"]
        assert parent["state"] == "running" and not tasks["mixed/child"]["attempts"]
        (attempt,) = parent["attempts"]
        result = root / "attempts" / attempt["id"] / "result"
        (outcome,) = result.rglob("outcome.json")
        sealed = outcome.read_bytes()
        assert json.loads(sealed)["state"] == ("failed" if fail else "completed")
        (result / "catalog.sqlite").rmdir()
        tasks = call("resume", root, code=int(fail))["tasks"]
        (row,) = tasks["mixed/parent"]["attempts"]
        assert row["id"] == attempt["id"] and row["recoveries"] == 1
        assert row["state"] == json.loads(sealed)["state"] and outcome.read_bytes() == sealed
        assert row["latest_common_step"] == (4 if fail else 5)
        assert tasks["mixed/child"]["state"] == "completed"
        child = root / "attempts" / tasks["mixed/child"]["selected"] / "result"
        report = json.loads((child / "reports/summary.json").read_bytes())
        assert report["sample_streams"][0]["values"] == [1, 2, 4, 8, 16, 32]
        call("reindex", root)
