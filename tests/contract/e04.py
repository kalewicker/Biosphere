"""E04 · Read the same trajectory headless and with an independent viewer attached."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

CLI, RECEIPT = map(Path, sys.argv[1:])
ROOT = Path(__file__).resolve().parents[2]
VIEW = [sys.executable, ROOT / "apps/viewer/view.py"]
LIFE = ROOT / "examples/life.yaml"
ORACLE = json.loads((ROOT / "tests/fixtures/expected.json").read_bytes())


def call(*args, code=0):
    p = subprocess.run(args, text=True, capture_output=True, timeout=30)
    assert p.returncode == code, (args, p.stdout, p.stderr)
    return p.stderr


def page(path):
    payload = path.read_text().split('<script id="recording" type="application/json">')[1]
    return json.loads(payload.split("</script>")[0])


def check(folder):
    report = json.loads((folder / "reports/summary.json").read_text())
    assert report["planned"] == report["completed"] == 2
    assert [r["value"] for r in report["runs"]] == [5, 4]
    assert report["comparison"] == dict(first_count_difference=25, first_frame_difference=28)
    for row, trace in zip(report["runs"], report["life"], strict=True):
        assert trace["dispatches"] == 48 and trace["backend"] == "cpu"
        assert trace["counts"] == list(map(len, ORACLE[row["treatment"]]))
        assert trace["frames"] == list(range(0, 49, 4))
    return report


def fingerprints(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    headless, attached = tmp / "headless", tmp / "attached"
    call(CLI, "run", LIFE, headless)
    baseline = check(headless)
    html = tmp / "attached.html"
    viewer = subprocess.Popen([*VIEW, attached, html, "--follow"], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 10
        while not html.exists() and time.monotonic() < deadline and viewer.poll() is None:
            time.sleep(.005)
        assert html.exists() and not page(html)["recorded"]
        call(CLI, "run", LIFE, attached)
        stdout, stderr = viewer.communicate(timeout=15)
        assert viewer.returncode == 0 and "Recorded 26 frames" in stdout, (stdout, stderr)
        pages = json.loads(stdout.split("Preview pages ")[1].splitlines()[0])
        assert pages["offered"] == pages["consumed"] + pages["dropped"]
        assert pages["consumed"] > 0 and "Preview generation" in stdout, "viewer received no frames before report publication"
    finally:
        if viewer.poll() is None:
            viewer.kill()
            viewer.wait()
    observed = check(attached)
    assert baseline["study_sha256"] == observed["study_sha256"]
    assert baseline["life"] == observed["life"]
    assert baseline["runs"] == observed["runs"]
    before = fingerprints(headless)
    call(*VIEW, headless, tmp / "offline.html")
    assert fingerprints(headless) == before
    assert html.read_bytes() == (tmp / "offline.html").read_bytes()
    data = page(html)
    assert data["recorded"] and data["comparison"] == observed["comparison"]
    for row in data["runs"]:
        truth = ORACLE[row["name"]]
        assert row["counts"] == list(map(len, truth))
        assert list(map(int, row["frames"])) == list(range(0, 49, 4))
        for tick, frame in row["frames"].items():
            assert (frame["width"], frame["height"]) == (11, 9)
            assert [i for i, v in enumerate(frame["values"]) if v] == sorted(
                y*11+x for x, y in truth[int(tick)])
    bad = tmp / "invalid.yaml"
    bad.write_text(LIFE.read_text().replace("fixed_zero", "wrap"))
    diagnostic = call(CLI, "run", bad, tmp / "invalid", code=2)
    assert all(term in diagnostic for term in ("wall", "/model/parameters/boundary", "wrap",
                                               "periodic", "fixed_zero")), diagnostic
    assert not (tmp / "invalid").exists()
    assert "outside" in call(*VIEW, headless, headless / "bad.html", code=2)
    next(headless.rglob("28.life")).write_bytes(b"corrupt")
    assert "digest mismatch" in call(*VIEW, headless, tmp / "bad.html", code=1)
    for name in ("gray-scott", "hypergraph"):
        call(CLI, "run", ROOT / f"examples/{name}.yaml", tmp / name)
        call(*VIEW, tmp / name, tmp / f"{name}.html")
        frames = page(tmp / f"{name}.html")["runs"][0]["frames"]
        if name == "gray-scott":
            assert len(frames) == 17
            for t, frame in frames.items():
                assert len(frame["values"]) == 63
                raw = next((tmp / name).rglob(f"{t}.field")).read_bytes()
                assert frame["values"] == [v for _, v in struct.iter_unpack("<ff", raw[36:])]
        else:
            assert len(frames) == 2
            assert {str(i): nodes for i, *nodes in frames["1"]["edges"]} == ORACLE["graph"]["output"]
    receipt = dict(test="E04", backend="cpu", study_sha256=observed["study_sha256"],
                   comparison=observed["comparison"], invalid=diagnostic.strip(),
                   viewer_attached_before_launch=True, preview_received=True,
                   headless_and_attached_pages_identical=True,
                   attempts_ms={mode: [a["elapsed_ms"] for a in report["attempts"]]
                                for mode, report in [("headless", baseline), ("attached", observed)]},
                   runs=[dict(treatment=r["treatment"], final_live_count=r["value"],
                              counts=len(t["counts"]), frames=len(t["frames"]),
                              final_sha256=t["sha256"]["48"])
                         for r, t in zip(observed["runs"], observed["life"], strict=True)])
    RECEIPT.write_text(json.dumps(receipt, indent=2, sort_keys=True)+"\n")
