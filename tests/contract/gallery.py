"""Check the delivered gallery outside the checkout with fresh and reindexed reports."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    result = subprocess.run([cli, *args], cwd=tmp, check=False, capture_output=True, timeout=40)
    assert result.returncode == code, (args, result.returncode, result.stderr[-500:])
    return json.loads(result.stdout) if code != 2 else result.stderr.decode()


def exercise(slug, number):
    root = tmp / f"{slug} project {number}"
    project = call("gallery", "create", slug, root)
    assert all(t["state"] == "queued" and not t["attempts"] for t in project["tasks"].values())
    assert not (root / "attempts").exists()
    assert "Run the starter" in call("gallery", "verify", root, code=2)
    assert "new project" in call("gallery", "create", slug, root, code=2)
    run = call("project", "run", root, code=int(slug in ("missing", "capacity")))
    task = run["tasks"]["starter/model"]
    assert task["state"] == {"missing": "failed", "capacity": "stopped"}.get(slug, "completed")
    result = call("gallery", "verify", root)
    assert result["passed"] and result["expected"] == result["observed"]
    assert result["study_sha256"] == task["study"] and (root / result["report"]).is_file()
    head = run["head"]
    if number == 1:
        call("project", "reindex", root)
        assert call("gallery", "verify", root) == result
        assert call("project", "status", root)["head"] == head
    if slug == "missing":
        assert result["observed"]["values"] == [1, None, 9]
    if slug == "capacity":
        assert run["tasks"]["starter/child"]["state"] == "completed"
        assert result["observed"] == {"parent": 16, "reason": "edge_capacity", "child": 32}
    if number == 2:
        source = root / "starter/study.yaml"
        source.write_text("private edits")
        assert "differs" in call("gallery", "verify", root, code=2)
        call("gallery", "create", slug, root, code=2)
        assert source.read_text() == "private edits"
    return result


with TemporaryDirectory() as temp:
    tmp = Path(temp)
    supplied = Path(sys.argv[1]).resolve()
    if (supplied.parents[1] / "share/biosphere").is_dir():
        cli = supplied
    else:
        subprocess.run(
            ["cmake", "--install", supplied.parent, "--prefix", tmp / "install"],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        cli = tmp / "install/bin/biosphere"
    cards = call("gallery", "list")
    assert [c["id"] for c in cards] == ["W01", "W02", "W03", "W04", "E01", "E01b", "X01"]
    assert "Unknown starter" in call("gallery", "create", "../study", tmp / "bad", code=2)
    assert not (tmp / "bad").exists()
    for c in cards:
        slug = c["slug"]
        assert exercise(slug, 1) == exercise(slug, 2)
    # Parallel arcs remain distinct under label and storage permutations.
    exe = cli.parents[1] / "libexec/biosphere/gallery-degree"
    spec = {
        "vertices": ["Z", "X", "Y"],
        "arcs": [["X", "Z"], ["X", "X"], ["Y", "X"], ["Y", "X"]],
        "subject": "X",
    }
    for direction, expected in (("incoming", 3), ("outgoing", 2), ("absent", None)):
        out = tmp / direction
        out.mkdir()
        if direction == "absent":
            spec["arcs"][0][1] = "unknown"
        job = tmp / "job.json"
        job.write_text(
            json.dumps(
                {
                    "run_id": "run",
                    "attempt_id": "try",
                    "parameters": dict(
                        spec, direction="incoming" if expected is None else direction
                    ),
                }
            )
        )
        process = subprocess.run([exe, job, out], capture_output=True, check=False)
        if expected is None:
            assert process.returncode != 0 and not (out / "result.json").exists()
        else:
            assert (
                process.returncode == 0
                and json.loads((out / "result.json").read_bytes())["value"] == expected
            )
