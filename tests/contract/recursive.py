"""SUB10. Independent ordered pointer and checkpoint oracle plus recovery boundaries."""

import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parents[2]
example = json.loads((root / "examples/recursive.json").read_text())


def call(*args, code=0):
    proc = subprocess.run([cli, *map(str, args)], capture_output=True, check=False, timeout=20)
    assert proc.returncode == code, (args, proc.stderr)
    return json.loads(proc.stdout) if proc.stdout else None


def oracle(generation):
    rows = [[0, 1, 2], [2], []]
    epochs = [0, 0, 0]
    frontier = [2]
    for depth in range(1, generation + 1):
        new = []
        for parent in frontier:
            children = [len(rows), len(rows) + 1]
            rows[parent] = [0, *children]
            epochs.extend([depth] * 2)
            rows.extend([[], []])
            new.extend(children)
        frontier = new
    data = struct.pack("<8sII", b"BSRCRS01", generation, len(rows))
    data += struct.pack(f"<{len(rows)}I", *epochs)
    for row in rows:
        data += struct.pack("<I", len(row))
        data += b"".join(struct.pack("<II", i, epochs[i]) for i in row)
    return data


with TemporaryDirectory() as directory:
    tmp = Path(directory)
    source = tmp / "plan.json"

    def run(name, plan, parent=None, code=0):
        source.write_text(json.dumps(plan))
        result = call(
            "recursive", source, tmp / name, *([tmp / parent] if parent else []), code=code
        )
        if code == 2:
            assert not (tmp / name).exists()
            return
        assert result == json.loads((tmp / name / "report.json").read_text())
        data = (tmp / name / "state.bin").read_bytes()
        assert data == oracle(result["generation"])
        assert result["state_sha256"] == hashlib.sha256(data).hexdigest()
        assert result["checkpoint_bytes"] == len(data)
        if parent is None:
            forecast = call("recursive-plan", source)
            assert forecast == {k: result[k] for k in forecast}
        return result

    seed = {**example, "generations": 0, "unfold_depth": 2}
    base = run("seed", seed)
    assert base["once"] == {
        "policy": "once",
        "visits": 3,
        "unique_discovered": 3,
        "links": 4,
        "repeated_targets": 2,
        "evaluated_depth": 1,
        "budget_stop": False,
    }
    assert base["unfold"]["visits"] == 8 and base["unfold"]["links"] == 7
    same = run("same", seed, "seed")
    for key in ("once", "unfold", "state_sha256"):
        assert same[key] == base[key]
    tiny = run("tiny", {**seed, "visit_cap": 2})
    assert tiny["once"]["budget_stop"] and tiny["unfold"]["budget_stop"]
    assert tiny["state_sha256"] == base["state_sha256"]
    limited = run("limited", example, code=1)
    assert limited["generation"] == 3 and limited["nodes"] == 17
    assert limited["stop_reason"] == "node_cap" and limited["attempts"][-1]["nodes"] == 33
    wider = {**example, "node_cap": 33}
    for key, bound in (("frontier_cap", 16), ("workspace_bytes", 1600), ("checkpoint_bytes", 672)):
        stop = run(key, {**wider, key: bound - 1}, code=1)
        assert stop["stop_reason"] == key and stop["state_sha256"] == limited["state_sha256"]
        assert run(key + "-exact", {**wider, key: bound})["generation"] == 4
    child = run("child", wider, "limited")
    assert child["start"] == 3 and child["parent_sha256"] == limited["state_sha256"]
    assert child["state_sha256"] == run("fresh", wider)["state_sha256"]
    assert (tmp / "limited/state.bin").read_bytes() == oracle(3)
    run("smaller", example, "child", code=2)
    run("invalid", {**seed, "node_cap": True}, code=2)
    run("overflow", {**seed, "generations": 2**32}, code=2)
    run("negative", {**seed, "unfold_depth": -1}, code=2)
    call("recursive", root / "examples/recursive.json", tmp / "seed", code=2)
    assert (tmp / "seed/state.bin").read_bytes() == oracle(0)

    # Also forge matching digests to exercise two-pass decoding and law validation.
    corrupt = tmp / "corrupt"
    corrupt.mkdir()
    data = oracle(0)
    (corrupt / "report.json").write_text(json.dumps(base))
    (corrupt / "state.bin").write_bytes(data + b"x")
    run("digest", seed, "corrupt", code=2)
    for index, bad in enumerate(
        [
            data[:-1],
            data + b"x",
            *[
                data[:pos] + struct.pack("<I", n) + data[pos + 4 :]
                for pos, n in (
                    (8, 31),
                    (12, 2**32 - 1),
                    (28, 4),
                    (32, 3),
                    (36, 1),
                    (40, 2),
                    (60, 1),
                )
            ],
        ]
    ):
        (corrupt / "state.bin").write_bytes(bad)
        (corrupt / "report.json").write_text(
            json.dumps({"state_sha256": hashlib.sha256(bad).hexdigest()})
        )
        run(f"forged{index}", seed, "corrupt", code=2)

    model = call("plan", root / "examples/growth.yaml")["recipe"]
    model["model"]["initial"]["edges"][0]["id"] = 2**32 - 3
    source.write_text(json.dumps(model))
    (forecast,) = call("plan", source)["growth_forecast"].values()
    assert forecast["stop_reason"] == "id_exhaustion" and forecast["edges"] == 1

    # Exercise the largest whole cohort, including a second capacity stop on restore.
    maximum = {
        **example,
        "node_cap": 1048576,
        "frontier_cap": 1048576,
        "generations": 32,
        "workspace_bytes": 2**32 - 1,
        "checkpoint_bytes": 2**32 - 1,
        "visit_cap": 4000000,
    }
    source.write_text(json.dumps(maximum))
    predicted = call("recursive-plan", source)
    assert predicted["generation"] == 18 and predicted["attempts"][-1]["nodes"] == 1048577
    previous = call("recursive", source, tmp / "max", code=1)
    restored = call("recursive", source, tmp / "again", tmp / "max", code=1)
    assert previous["once"]["visits"] == 524289 and previous["once"]["links"] == 786433
    assert previous["once"] == restored["once"]
    assert previous["checkpoint_bytes"] == predicted["checkpoint_bytes"] == 10485792
    assert (tmp / "max/state.bin").read_bytes() == (tmp / "again/state.bin").read_bytes()
