"""Verify a relocated SDK against foreign CPU pages and independent online observations."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def check(folder):
    from biosphere_analysis.segments import read_segment

    doc = json.loads((folder / "expected.json").read_bytes())
    rows = [row for page in doc["pages"] for row in read_segment(folder, page)]

    def key(row):
        return row["attempt_id"], row["series"], row["step"]

    assert rows and sorted(rows, key=key) == sorted(doc["observations"], key=key)
    page = doc["pages"][0]

    def reject(descriptor, error):
        try:
            read_segment(folder, descriptor)
        except ValueError as exc:
            assert error in str(exc), exc
        else:
            raise AssertionError("accepted malformed observation")

    reject(dict(page, run_id="wrong"), "identity")
    reject(dict(page, offsets=[-1] * 9), "offset")
    (folder / "segments" / (page["sha256"] + ".parquet")).write_bytes(b"truncated")
    reject(page, "corrupt")
    print(folder.name, len(rows), "rows checked")


def client(prefix, source):
    root = prefix.parent
    sys.path.insert(0, str(prefix / "share/biosphere/analysis"))
    # Move the data separately from the SDK, including a non-ASCII path.
    for model in ("life", "gray-scott", "hypergraph", "growth"):
        check(shutil.copytree(source / model, root / "Δ recording" / model))
    reference = source / "reference"
    report = root / "recomputed"
    launcher = (
        prefix
        / "bin"
        / ("biosphere-analyze.cmd" if sys.platform == "win32" else "biosphere-analyze")
    )
    for args in (["recompute", reference, report], ["verify", report]):
        subprocess.run([launcher, *args], cwd=root, check=True, timeout=40)
    for name in ("series.json", "histograms.jsonl", "report.json", "report.md"):
        assert (reference / name).read_bytes() == (report / name).read_bytes(), name


if sys.argv[1] == "--client":
    client(Path(sys.argv[2]), Path(sys.argv[3]))
else:
    # Windows keeps DLLs mapped until the reader exits. Require successful
    # removal of the entire moved SDK after a real client lifetime.
    with tempfile.TemporaryDirectory() as tmp:
        prefix = shutil.copytree(sys.argv[1], Path(tmp) / "moved SDK")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                Path(__file__).resolve(),
                "--client",
                prefix,
                Path(sys.argv[2]).resolve(),
            ],
            cwd=tmp,
            check=True,
            timeout=100,
        )
