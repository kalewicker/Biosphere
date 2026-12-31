"""LIB05. Launch the relocated catalog and reject broken and misleading recipes."""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]


def call(*args, code=0):
    p = subprocess.run([cli, *args], cwd=tmp, capture_output=True, check=False, timeout=45)
    assert p.returncode == code, (args, p.stderr, p.stdout[-256:])
    return p.stderr.decode() if code else json.loads(p.stdout)


def budget_checks():
    from runtime import families, family_budget

    # Planning can invoke the native planners. It must never start a run,
    # including when the last family exceeds capacity.
    commands = []
    original = families.call

    def planner(binary, folder, action, *args, **kwargs):
        assert action in ("plan", "recursive-plan"), action
        commands.append(action)
        return original(binary, folder, action, *args, **kwargs)

    with patch.object(families, "call", planner):
        p = families.run(cli.parent, "all", plan_only=True)
        assert commands.count("plan") == 6 and commands.count("recursive-plan") == 2
        assert max(p["cases"], key=lambda c: c["reference"]["workspace_bytes"])["id"] == "SUB12"
        for field, limit in (("workspace", "workspace_bytes"), ("trace", "trace_bytes_bound")):
            try:
                families.run(cli.parent, "all", **{field: p[limit] - 1})
            except ValueError as exc:
                assert f"{field} requires {p[limit]} bytes" in str(exc), exc
            else:
                raise AssertionError("underfunded family admitted")
    graph = p["cases"][2]
    assert graph["reference"]["buffers"]["sort"] == 160 and not graph["null"]["buffers"]["sort"]
    assert p["cases"][4]["reference"]["buffers"]["pairs"] == 3 * 16
    assert p["cases"][9]["reference"]["native"]["checkpoint_bytes"] == 352
    assert p["cases"][9]["null"]["native"]["checkpoint_bytes"] == 72
    for field in ("rows_bound", "row_bytes_bound", "endpoint_bytes_bound", "trace_bytes_bound"):
        try:
            family_budget.verify({**graph["reference"], field: 0}, {"count": 1}, [{"id": 1}], {})
        except ValueError as exc:
            assert "exceeded" in str(exc)
        else:
            raise AssertionError("invalid observation admitted")
    return p


def desktop():
    from PySide6.QtWidgets import QApplication

    from runtime.family_window import FamilyWindow

    app = QApplication([])
    window = FamilyWindow(cli.parent)
    window.show()
    assert window.choice.count() == 12
    launches = [(i, "cpu", expected) for i, expected in enumerate(results)]
    if "--device" in sys.argv:
        backend = sys.argv[sys.argv.index("--device") + 1]
        row = call(*command, "--run", "SUB03", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((2, backend, row))
        row = call(*command, "--run", "SUB05", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((4, backend, row))
        row = call(*command, "--run", "SUB06", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((5, backend, row))
        row = call(*command, "--run", "SUB07", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((6, backend, row))
        row = call(*command, "--run", "SUB08", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((7, backend, row))
        row = call(*command, "--run", "SUB09", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((8, backend, row))
        row = call(*command, "--run", "SUB10", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((9, backend, row))
        row = call(*command, "--run", "SUB11", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((10, backend, row))
        row = call(*command, "--run", "SUB12", "--backend", backend)[0]
        assert row["view"]["placement"]["backend"] == backend
        launches.append((11, backend, row))
    for i, backend, expected in launches:
        window.choice.setCurrentIndex(i)
        assert window.backend.isVisible() == (i in (2, 4, 5, 6, 7, 8, 9, 10, 11))
        index = window.backend.findData(backend)
        assert index >= 0
        window.backend.setCurrentIndex(index)
        assert not window.tabs.isTabVisible(1)
        window.run.click()
        assert not window.choice.isEnabled() and not window.backend.isEnabled()
        deadline = time.monotonic() + 30
        while not window.run.isEnabled():
            app.processEvents()
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert window.status.text() == f"Verified on {backend.upper()}", window.report.toPlainText()
        assert json.loads(window.report.toPlainText()) == [expected]
        for index, panel, key in ((1, window.reference, "view"), (2, window.control, "null_view")):
            window.tabs.setCurrentIndex(index)
            assert window.tabs.isTabVisible(index)
            assert f"{expected[key]['resources']['trace_bytes']:,} /" in panel.resources.text()
            rows = expected[key]["rows"]
            assert panel.table.rowCount() == len(rows)
            for irow, row in enumerate(rows):
                assert [panel.table.item(irow, j).text() for j in range(len(row))] == list(
                    map(str, row.values())
                )
        assert expected["diagnostic"] in window.diagnostic.text()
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
    plan = budget_checks()
    assert plan == call(*command, "--plan", "all")
    workspace = plan["workspace_bytes"]
    trace = plan["trace_bytes_bound"]
    assert "workspace requires" in call(
        *command, "--run", "all", "--workspace-bytes", str(workspace - 1), code=2
    )
    assert "trace requires" in call(
        *command, "--run", "all", "--trace-bytes", str(trace - 1), code=2
    )
    results = call(
        *command, "--run", "all", "--workspace-bytes", str(workspace), "--trace-bytes", str(trace)
    )
    total_trace = 0
    peak = 0
    bounds = [9504, 1008, 4, 20, 36, 2, 5, 6, 4, 100000, 36, 2048]
    actual = [9504, 1008, 4, 3, 12, 2, 2, 5, 4, 493, 36, 20]
    nulls = [9504, 1008, 0, 0, 0, 0, 0, 1, 4, 24, 36, 18]
    for i, (card, result) in enumerate(zip(catalog, results, strict=True)):
        assert all(result[k] == v for k, v in card.items())
        assert plan["cases"][i]["id"] == card["id"]
        for arm, key, endpoint in (
            ("reference", "view", "observed"),
            ("null", "null_view", "null"),
        ):
            expected = plan["cases"][i][arm]
            actual_bytes = result[key]["resources"]
            assert actual_bytes["plan"] == expected
            assert expected["workspace_bytes"] == sum(expected["buffers"].values())
            peak = max(peak, expected["workspace_bytes"])
            total_trace += expected["trace_bytes_bound"]
            for field, value in (
                ("trace_bytes", result[key]["rows"]),
                ("endpoint_bytes", result[endpoint]),
            ):
                length = len(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
                assert length == actual_bytes[field] <= expected[field + "_bound"]
        assert result["backend"] == "cpu" and result["observed"] == card["expected"]
        assert result["null"] == card["null_expected"] != result["observed"]
        assert result["view"]["work"]["bound"] == bounds[i]
        assert result["view"]["work"]["observed"] == actual[i]
        assert result["null_view"]["work"]["observed"] == nulls[i]
        assert result["view"]["rows"] != result["null_view"]["rows"]
        assert result["diagnostic"] and result["null_sha256"] != result["invalid_sha256"]
    assert (peak, total_trace) == (workspace, trace)
    assert all(r["torus"] == r["wall"] == 4 for r in results[0]["null_view"]["rows"])
    assert all((r["u"], r["v"]) == (1, 0) for r in results[1]["null_view"]["rows"])
    assert results[0]["view"]["rows"][-1] == {"tick": 48, "torus": 5, "wall": 4}
    assert results[7]["null_view"]["rows"][0]["draft"] == []
    assert results[10]["null_view"]["rows"] == [
        {"vertex": i, "x": x, "y": y} for i, (x, y) in enumerate([(0, 0), (2, 0), (0, 1)])
    ]
    assert "unknown family" in call(*command, "--run", "SUB13", code=2)
    if "--qt" in sys.argv:
        desktop()
    assets = runtime / "examples/families"
    for backend in ("metal", "cuda", "rocm"):
        if not (cli.parent / f"biosphere-graph-{backend}").is_file():
            assert "unavailable graph backend" in call(
                *command, "--run", "SUB03", "--backend", backend, code=2
            )
            assert "unavailable graph backend" in call(
                "substrate", assets / "graph.json", "--backend", backend, code=2
            )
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
