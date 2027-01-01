"""Run native protocol-v1 CPU workers against independent E02 frames from a full install."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "benchmarks"))
import e02


def export(binary, dest):
    dest.mkdir()
    for world, (_, _, ext, _, end) in e02.WORLDS.items():
        frames, _ = e02.execute(binary, "cpu", world, end)
        for tick, raw in enumerate(frames):
            (dest / f"{tick}.{ext}").write_bytes(raw)


def exercise(prefix, source):
    def exe(name):
        return prefix / "bin" / ("biosphere-" + name + (".exe" if os.name == "nt" else ""))

    def run(world, stop, *, restore=False, corrupt=False, traced=False):
        example, engine, ext, point, _ = e02.WORLDS[world]
        recipe = prefix / "share/biosphere/examples" / (example + ".yaml")
        plan = json.loads(subprocess.check_output([exe("compile"), recipe], timeout=15))
        row = plan["jobs"][0]
        record = plan["recipe"]["record"]
        record["checkpoint_every"] = 1
        if world == "L1":
            for observer in record["observations"]:
                observer["every"] = 1
        command = [exe("trace"), ext] if traced else [exe(engine)]
        job = {
            "protocol": 1,
            "backend": "cpu",
            "binary_sha256": e02.sha(command[0].read_bytes()),
            "model": plan["models"][row["model_sha256"]],
            "record": record,
            "seed": row["seed"],
            "stop": stop,
            "run_id": row["run_id"],
        }
        with tempfile.TemporaryDirectory(prefix="worker job ") as tmp:
            root = Path(tmp)
            out = root / "output"
            out.mkdir()
            start = point if restore else 0
            if restore:
                raw = (source / f"{start}.{ext}").read_bytes()
                job["restore"] = {"tick": start, "sha256": e02.sha(raw)}
                (root / f"restore.{ext}").write_bytes(raw[:-1] if corrupt else raw)
            job["attempt_id"] = e02.sha(e02.canonical(job))
            request = root / "input.json"
            request.write_bytes(e02.canonical(job))
            result = subprocess.run(
                [*command, request, out], capture_output=True, timeout=40, check=False
            )
            if corrupt:
                assert result.returncode == 1 and not list(out.iterdir()), result
                return
            assert result.returncode == 0, result.stderr
            assert not traced or result.stdout
            trace = json.loads((out / "evidence.json").read_bytes())
            e02.placement(world, "cpu", trace["placement"], stop - start)
            for tick in range(start, stop + 1):
                name = f"{tick}.{ext}"
                frame = (out / name).read_bytes()
                assert frame == (source / name).read_bytes(), name
                e02.oracle(world, tick, frame)
                manifest = json.loads((out / f"{tick}.manifest.json").read_bytes())
                assert e02.sha(frame) == trace["sha256"][str(tick)] == manifest["sha256"]
            assert not list(out.glob("*.tmp"))
            assert (out / "result.json").is_file()

    for world, (_, _, _, point, end) in e02.WORLDS.items():
        run(world, end)
        run(world, point, restore=True)
        run(world, end, restore=True)
        run(world, end, restore=True, corrupt=True)
        run(world, end, traced=True)
        print(world, end + 1, "frames verified")

    def pipe(name, data, *args):
        return subprocess.check_output([exe(name), *args], input=data, timeout=20)

    seed = bytes([1, 1, 1]) + bytes(253)
    # The horizontal blinker crosses the top edge of this periodic grid.
    vertical = bytearray(256)
    for row in (15, 0, 1):
        vertical[16 * row + 1] = 1
    assert pipe("rules", seed, "8", "12", "1") == seed + vertical
    for kind in ("life", "field"):
        frames = pipe("projection", bytes(4096), kind, "2")
        assert len(frames) == 3 * 1034
        for i in range(3):
            assert frames[i * 1034 + 8 : (i + 1) * 1034] == bytes([1, 1]) + bytes(1024)
    state = {
        "arm": "static4",
        "sensors": list(range(12)),
        "prune": list(range(8)),
        "initial": [1] * 12,
        "episode": 0,
        "next": 4,
        "work": 0,
        "units": [{"id": i, "weight": 1, "usage": 0} for i in range(4)],
    }
    batch = e02.canonical([{"state": state, "cues": [0, 15]}])
    assert json.loads(pipe("neural", batch)) == [{"state": state, "actions": [-1, 1]}]


if sys.argv[1] == "export":
    export(Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
elif sys.argv[1] == "verify":
    exercise(Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
else:
    raise SystemExit("expected export BIN DATA or verify PREFIX DATA")
