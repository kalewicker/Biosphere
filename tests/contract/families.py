"""LIB05. Launch the relocated catalog and reject broken and misleading recipes."""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, *args], cwd=tmp, capture_output=True, check=False, timeout=45)
    assert p.returncode == code, (args, p.stderr, p.stdout[-256:])
    return p.stderr.decode() if code else json.loads(p.stdout)


def desktop():
    from PySide6.QtWidgets import QApplication

    from runtime.family_window import FamilyWindow

    app = QApplication([])
    window = FamilyWindow(cli.parent)
    window.show()
    assert window.choice.count() == 12
    for i, expected in enumerate(results):
        window.choice.setCurrentIndex(i)
        window.run.click()
        assert not window.choice.isEnabled()
        deadline = time.monotonic() + 30
        while not window.run.isEnabled():
            app.processEvents()
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert window.status.text() == "Verified on CPU", window.report.toPlainText()
        assert json.loads(window.report.toPlainText()) == [expected]
    window.close()


with TemporaryDirectory() as folder:
    tmp = Path(folder).resolve()
    prefix = tmp / "installation"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    prefix = prefix.rename(tmp / "moved installation")
    cli = prefix / "bin/biosphere"
    runtime = prefix / "share/biosphere/project-runtime"
    sys.path.insert(0, str(runtime))
    command = ("project", "families")
    catalog = call(*command)
    assert [c["id"] for c in catalog] == [f"SUB{i:02}" for i in range(1, 13)]
    results = call(*command, "--run", "all")
    assert results == [{**c, "backend": "cpu", "observed": c["expected"]} for c in catalog]
    assert "unknown family" in call(*command, "--run", "SUB13", code=2)
    if "--qt" in sys.argv:
        desktop()
    assets = runtime / "examples/families"
    graph = assets / "graph.json"
    data = json.loads(graph.read_bytes())
    data["initial"]["links"].append([5, 8, 999])
    graph.write_text(json.dumps(data))
    call("substrate", graph, code=2)
    assert "changed input" in call(*command, "--run", "SUB03", code=2)
    data["initial"]["links"].pop()
    data["initial"]["links"].pop()
    graph.write_text(json.dumps(data))
    locks = assets / "locks.json"
    manifest = json.loads(locks.read_bytes())
    manifest["graph.json"] = hashlib.sha256(graph.read_bytes()).hexdigest()
    locks.write_text(json.dumps(manifest))
    assert "SUB03 expected" in call(*command, "--run", "all", "--quiet", code=2)
    del manifest["graph.json"]
    locks.write_text(json.dumps(manifest))
    assert "incomplete family catalog" in call(*command, code=2)
