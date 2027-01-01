"""MET13. Relocated analysis-only prefix, detached data and independent consumers."""

import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(sys.argv[1]).resolve()


def call(*cmd, code=0, **options):
    p = subprocess.run(cmd, capture_output=True, check=False, timeout=40, **options)
    assert p.returncode == code, (cmd, p.stderr[-1000:])
    return p.stderr if code else p.stdout


def inventory(folder):
    return {
        p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    stage = tmp / "stage"
    call("cmake", "--install", CLI.parent, "--component", "Analysis", "--prefix", stage)
    prefix = stage.rename(tmp / "analysis only")
    launcher = prefix / "bin/biosphere-analyze"
    assert list((prefix / "bin").iterdir()) == [launcher]
    package = prefix / "share/biosphere/analysis"
    assert not (package.parent / "project-runtime").exists()
    tools = tmp / "tools"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    env = {"PATH": str(tools), "PYTHONNOUSERSITE": "1", "HOME": str(tmp)}

    def standalone(*args, code=0):
        return call(sys.executable, "-I", "-S", "-B", launcher, *args, cwd=tmp, env=env, code=code)

    def python(source, *args, code=0):
        return call(
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            """
import sys,json,importlib.util
sys.path.insert(0,sys.argv[1])
for package in ("engines","runtime","science","PySide6","biosphere"):
    assert importlib.util.find_spec(package) is None
from biosphere_analysis.segments import read_segment
from biosphere_analysis.recordings import recompute
"""
            + source,
            package,
            *args,
            cwd=tmp,
            env=env,
            code=code,
        )

    call(launcher, "--help", cwd=tmp, env=env)
    # A separate C client consumes the installed header and library only.
    client = tmp / "consumer.c"
    client.write_text("""#include <biosphere_analysis.h>
#include <stdio.h>
int main(int argc, char **argv) {
    const char *data = NULL;
    if (argc != 3) return 2;
    int rc = biosphere_read_segment_v1(argv[1], argv[2], &data);
    if (data) fprintf(rc ? stderr : stdout, "%s", data);
    biosphere_analysis_free_v1(data);
    return rc;
}
""")
    lib = package / "biosphere_analysis"
    exe = tmp / "reader"
    call(
        "cc",
        "-I",
        prefix / "include",
        client,
        "-L",
        lib,
        "-lbiosphere_analysis",
        "-Wl,-rpath," + str(lib),
        "-o",
        exe,
        cwd=tmp,
    )
    for model in ("life", "gray-scott", "hypergraph", "growth"):
        root = tmp / model
        call(CLI, "run", ROOT / f"examples/{model}.yaml", root, code=int(model == "growth"))
        summary = json.loads((root / "reports/summary.json").read_bytes())
        online = []
        for attempt in json.loads(call(CLI, "observe", root))["attempts"]:
            for series in attempt["series"]:
                for sample in series["samples"]:
                    online.append(
                        {
                            "run_id": attempt["run_id"],
                            "attempt_id": attempt["attempt_id"],
                            "step": sample["window"][0],
                            "series": series["observer"],
                            "selected": int(attempt["selected"]),
                            "inherited": int(sample["inherited"]),
                            "valid": int(sample["status"] == "valid"),
                            "value": sample["value"],
                            "missing_reason": sample["reason"],
                        }
                    )
        baseline = inventory(root)
        observed = tmp / (model + "-report")
        standalone("observe", root, observed)
        standalone("verify", observed)
        assert inventory(root) == baseline
        detached = tmp / (model + "-pages")
        pages = detached / "segments"
        pages.mkdir(parents=True)
        rows = []
        for d in summary["segments"]:
            name = d["sha256"] + ".parquet"
            shutil.copyfile(root / "segments" / name, pages / name)
            raw = json.dumps(d)
            page = json.loads(call(exe, detached, raw, cwd=tmp, env=env))
            assert page == json.loads(
                python(
                    "print(json.dumps(read_segment(sys.argv[2],json.loads(sys.argv[3]))))",
                    detached,
                    raw,
                )
            )
            rows.extend(page)

        def key(row):
            return row["attempt_id"], row["series"], row["step"]

        assert rows and sorted(rows, key=key) == sorted(online, key=key)
        if len(sys.argv) == 3:
            export = Path(sys.argv[2]).resolve() / model
            shutil.copytree(detached, export)
            (export / "expected.json").write_text(json.dumps({
                "pages": summary["segments"], "observations": online
            }))
        if model == "growth":
            assert any(r["value"] is None and not r["valid"] for r in rows)
        assert b"identity" in call(exe, detached, json.dumps(dict(d, run_id="wrong")), code=1)
        assert b"offset" in call(exe, detached, json.dumps(dict(d, offsets=[-1] * 9)), code=1)
        (pages / name).write_bytes(b"truncated")
        assert b"corrupt" in call(exe, detached, raw, code=1)

    reference = tmp / "reference"
    call(
        sys.executable,
        "-B",
        "-m",
        "science.measurements",
        "evaluate",
        ROOT / "examples/histograms.json",
        reference,
        "--survival",
        "3",
        cwd=ROOT,
    )
    if len(sys.argv) == 3:
        shutil.copytree(reference, Path(sys.argv[2]).resolve() / "reference")
    for original in (
        reference,
        tmp / "life-report",
        tmp / "gray-scott-report",
        tmp / "hypergraph-report",
        tmp / "growth-report",
    ):
        data = tmp / (original.name + "-raw")
        data.mkdir()
        for file in ("series.json", "histograms.jsonl"):
            shutil.copyfile(original / file, data / file)
        expected = inventory(original)
        before = inventory(data)
        dest = tmp / (original.name + "-again")
        standalone("recompute", data, dest, "--expect-series", before[Path("series.json")])
        assert inventory(data) == before and inventory(dest) == expected
        result = json.loads(python("print(json.dumps(recompute(sys.argv[2])) )", data))
        assert result == json.loads((original / "report.json").read_bytes())
        assert b"new output" in standalone("recompute", data, dest, code=1)
    reports = json.loads((tmp / "reference-again/report.json").read_bytes())["runs"]
    last = {r["run"]: r["measurements"][-1] for r in reports}
    assert math.isclose(last["turnover"]["js_divergence"]["value"], math.log(2))
    assert last["empty"]["total"] == {"value": 0, "status": "valid"}
    assert last["dropped"]["total"] == {"value": None, "status": "missing"}

    data = tmp / "reference-raw"
    rejected = tmp / "rejected"
    assert b"series digest" in standalone(
        "recompute", data, rejected, "--expect-series", "0" * 64, code=1
    )
    path = data / "histograms.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    rows[0]["count"] = -1
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert b"histogram digest" in standalone("recompute", data, rejected, code=1)
    meta = data / "series.json"
    source = json.loads(meta.read_bytes())
    source["histograms_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta.write_text(json.dumps(source))
    assert b"invalid complete census" in standalone("recompute", data, rejected, code=1)
    assert not rejected.exists()
