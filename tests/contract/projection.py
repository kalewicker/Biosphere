"""MET12. Installed workers, independent per-frame projections and replayed budget cuts."""

import json
import subprocess
import sys
import zlib
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def invoke(*args, fail=False):
    result = subprocess.run(
        [cli, "project", "compare-models", *args], capture_output=True, timeout=30, check=False
    )
    if fail:
        assert result.returncode == 2 and not result.stdout
    else:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from science.measurements import projection as panel
    from science.specimens import worlds

    cli = tmp / "bin/biosphere"
    preview = invoke("--preview")
    report = invoke()
    assert report["design"] == preview
    assert {"exact_recovery", "arithmetic_work", "material_lineage"} <= preview[
        "incomparable"
    ].keys()
    inputs = panel.seeds()
    assert [sum(x) for x in inputs] == [66, 67, 66, 67]
    assert inputs[0] != inputs[2] and inputs[1] != inputs[3]
    saved = tmp / "report.json"
    saved.write_text(json.dumps(report))
    assert invoke("--verify", saved)["verified"]
    worker = tmp / "bin/biosphere-projection"
    for model in ("life", "field"):
        run = report["runs"][model]
        fixed = run["work"]
        assert fixed["ticks"] == list(range(33)) and fixed["site_updates"] == 131072
        clock = run["clock_ns"]
        timed = run["wall"]
        if timed["status"] == "measured":
            for i, tick in enumerate(timed["ticks"]):
                assert clock[tick] <= 375000 * i < clock[tick + 1]
            assert timed["site_updates"] == timed["ticks"][-1] * 4096
        else:
            assert clock[1] > 12000000 or len(clock) == 2049
        frames = panel.capture(worker, model, inputs, 32)
        prior = None
        for arm, seed in enumerate(inputs):
            # Independently simulate each world with the portable E10 equations.
            with patch.multiple(worlds, N=32, W=32, H=32):
                if model == "life":
                    reference = worlds.life(seed, 32, None)
                else:
                    raw = worlds.field_header(0) + b"".join(
                        worlds.CELL.pack(0.5, 0.25) if x else worlds.CELL.pack(1, 0) for x in seed
                    )
                    reference = [raw]
                    for t in range(1, 33):
                        reference.append(worlds.update(reference[-1], t))
            for t, state in enumerate(reference):
                if arm % 2:
                    assert frames[t][1 + arm // 2] == (state == prior[t])
                for p, threshold in enumerate((0.125, 0.0625)):
                    flags = (
                        state
                        if model == "life"
                        else [v >= threshold for u, v in worlds.CELL.iter_unpack(state[36:])]
                    )
                    assert int.from_bytes(frames[t][3 + 2 * arm + p], "little") == sum(
                        int(v) << i for i, v in enumerate(flags)
                    )
            prior = reference
        for p, key in enumerate(("primary", "sensitivity")):
            for arm, name in enumerate(("structured", "permuted")):
                vec = fixed["projections"][key][name]
                masks = [row[3 + 4 * arm + p] for row in frames]
                active = [{i for i in range(1024) if m[i // 8] & (1 << (i % 8))} for m in masks]
                assert Fraction(vec["persistent_fraction"]) == Fraction(
                    len(set.intersection(*active)), 66
                )
                assert Fraction(vec["turnover"]) == Fraction(
                    sum(len(active[j] ^ active[j - 1]) for j in range(1, 33)), 32768
                )
                assert Fraction(vec["compressed_fraction"]) == Fraction(
                    len(zlib.compress(b"".join(masks), 9)), 4224
                )
                assert vec["recovery_sample"] == (1 if model == "life" else (3, 5)[p])
                assert vec["exact_state_recovery_sample"] == (1 if model == "life" else None)
    assert (
        report["comparisons"]["work"]["life_minus_field"]["primary"]["structured"][
            "persistent_fraction"
        ]
        == "-61/66"
    )
    assert panel.schedule([0] + [13000000] * 32, "wall") is None
    assert panel.schedule(list(range(2049)), "wall") is None
    assert panel.contrast(dict(vec, recovery_sample=None), vec)["recovery_sample"] is None
    for change in ("clock", "summary", "projection"):
        bad = json.loads(saved.read_text())
        if change == "clock":
            bad["runs"]["life"]["clock_ns"][1] = -1
        elif change == "summary":
            bad["comparisons"]["work"]["status"] = "unavailable"
        else:
            del bad["design"]["incomparable"]["exact_recovery"]
        corrupt = tmp / "bad.json"
        corrupt.write_text(json.dumps(bad))
        invoke("--verify", corrupt, fail=True)
