"""Installed passive cable tests with analytical modes and an independent dense solve."""

import hashlib
import itertools
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory


def run(doc, prior=None, error=None):
    src = tmp / "input.json"
    src.write_text(json.dumps(doc))
    args = [cli, "substrate", src]
    if prior is not None:
        saved = tmp / "checkpoint.json"
        saved.write_text(json.dumps(prior))
        args.append(saved)
    result = subprocess.run(
        args, capture_output=True, text=True, timeout=20, check=False
    )
    if error:
        assert (
            result.returncode == 2 and not result.stdout and error in result.stderr
        ), result.stderr
        return None
    assert result.returncode == 0, result.stderr
    value = json.loads(result.stdout)
    assert value["placement"] == {
        "backend": "cpu",
        "precision": "fp64",
        "solver": "tree.backward_euler.v1",
    }
    assert value["max_residual_pA"] < 1e-8
    return value


def near(a, b, tol=1e-8):
    assert abs(a - b) < tol, (a, b)


def pair_decay():
    records = []
    errors = []
    for bins in (10, 100, 1000):
        dt = 10000 // bins
        data = run(dict(doc, clock=dict(doc["clock"], interval_us=dt)))
        near(data["layout"][1]["axial_to_parent_nS"], 5)
        assert len(data["frames"]) == bins
        old = [-60, -70]
        for k, f in enumerate(data["frames"], 1):
            assert f["time_us"] == k * dt
            v, w = f["voltage_mV"]
            near((v + w) / 2, -65)
            near(f["electrode_mV"], 10 / (1 + 1 / bins) ** k)
            left, right = f["axial_in_pA"]
            assert left == -right and left < 0
            near(left, 5 * (w - v))
            near(100 * (v - old[0]) / (dt / 1000), left)
            near(100 * (w - old[1]) / (dt / 1000), right)
            old = [v, w]
        last = data["frames"][-1]["electrode_mV"]
        errors.append(abs(last - 10 / math.e))
        records.append(
            {
                "interval_us": dt,
                "difference_mV": last,
                "continuous_error_mV": errors[-1],
                "peak_residual_pA": data["max_residual_pA"],
            }
        )
    assert errors[0] > errors[1] > errors[2] and errors[-1] < 0.002
    return records


def driven():
    # A signed 2 ms pulse on segment 20. Test mean and difference independently.
    pulse = dict(
        doc["electrode"],
        site=20,
        reference=10,
        start_us=2000,
        end_us=4000,
        current=[-50, "pA"],
    )
    config = dict(doc, electrode=pulse)
    result = run(config)
    mean, delta = -65, -10
    for i, frame in enumerate(result["frames"]):
        drive = -50 if 20 <= i < 40 else 0
        mean += drive * 0.1 / 200
        delta = (delta + drive * 0.1 / 100) / 1.01
        near(frame["electrode_mV"], delta)
        near(sum(frame["voltage_mV"]) / 2, mean)
    charge = sum(f["injected_fC"] for f in result["frames"])
    near(charge, -100)
    for m in (3, 9):
        fine = run(dict(config, subdivisions=m))
        for i, f in enumerate(fine["frames"]):
            v = f["voltage_mV"]
            near(f["electrode_mV"], v[m + m // 2] - v[m // 2])
            if i == 20:
                old = fine["frames"][19]["voltage_mV"]
                for j, (a, b) in enumerate(zip(v, old, strict=True)):
                    injected = (a - b) * 100 / m / 0.1 - f["axial_in_pA"][j]
                    near(injected, -50 if j == m + m // 2 else 0)
        near(sum(fine["frames"][-1]["voltage_mV"]) / (2 * m), mean)
    return charge


def dense(matrix, rhs):
    # Gauss-Jordan elimination with row pivoting, independent of tree order.
    n = len(rhs)
    rows = [row + [b] for row, b in zip(matrix, rhs, strict=True)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda j: abs(rows[j][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [x / rows[i][i] for x in rows[i]]
        for j in range(n):
            if j != i:
                rows[j] = [
                    a - rows[j][i] * b for a, b in zip(rows[j], rows[i], strict=True)
                ]
    return [r[-1] for r in rows]


def branch():
    y = deepcopy(doc)
    y["segments"].extend(
        [
            dict(
                doc["segments"][1],
                id=5,
                parent=20,
                leak=[2, "nS"],
                radius=[2, "um"],
                capacitance=[60, "pF"],
            ),
            dict(
                doc["segments"][1],
                id=30,
                parent=20,
                leak=[4, "nS"],
                length=[400 * math.pi, "um"],
                reversal=[-72, "mV"],
                capacitance=[120, "pF"],
            ),
        ]
    )
    y["electrode"].update(
        site=5, reference=30, start_us=1000, end_us=3000, current=[75, "pA"]
    )
    result = run(y)
    assert [s["segment"] for s in result["layout"]] == [10, 20, 5, 30]
    caps = [100, 100, 60, 120]
    leak = [0, 0, 2, 4]
    rev = [-65, -65, -65, -72]
    volts = [-60, -70, -70, -70]
    matrix = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        matrix[i][i] = caps[i] / 0.1 + leak[i]
    for i, j, g in ((0, 1, 5), (1, 2, 8), (1, 3, 10 / 3)):
        matrix[i][i] += g
        matrix[j][j] += g
        matrix[i][j] = matrix[j][i] = -g
    worst = 0
    for k, f in enumerate(result["frames"]):
        current = 75 if 10 <= k < 30 else 0
        assert f["injected_pA"] == current
        rhs = [caps[i] * volts[i] / 0.1 + leak[i] * rev[i] for i in range(4)]
        rhs[2] += current
        volts = dense(matrix, rhs)
        worst = max(
            worst, *(abs(a - b) for a, b in zip(volts, f["voltage_mV"], strict=True))
        )
        near(f["electrode_mV"], volts[2] - volts[3])
        near(sum(f["axial_in_pA"]), 0)
    assert worst < 1e-9
    near(sum(f["injected_fC"] for f in result["frames"]), 150)
    shuffled = deepcopy(y)
    shuffled["segments"].reverse()
    assert run(shuffled) == result
    for stop in (1000, 1700, 3000):
        prefix = run(dict(y, until_us=stop))
        suffix = run(shuffled, prefix)
        assert prefix["frames"] + suffix["frames"] == result["frames"]
        assert suffix["checkpoint"] == result["checkpoint"]
    run(dict(y, generation=2), prefix, error="matching cable")
    run(dict(y, subdivisions=3), prefix, error="matching cable")
    prefix["checkpoint"]["body"]["voltage_mV"][0] += 1
    run(y, prefix, error="intact cable")
    y["segments"][1]["parent"] = 5
    run(y, error="connected tree")
    return worst


def mesh():
    # Sealed cable on [0,2], step initial voltage. Keep backward Euler in time
    # for the cosine-series reference, refining only space.
    target = sum(
        40
        / math.pi
        * math.sin(k * math.pi / 2)
        * math.cos(k * math.pi / 4)
        / k
        / (1 + 0.1 * 0.05 * (k * math.pi / 2) ** 2) ** 100
        for k in range(1, 40, 2)
    )
    errors = []
    for m in (1, 3, 9, 27):
        data = run(dict(doc, subdivisions=m))
        layout = data["layout"]
        assert len(layout) == 2 * m
        assert layout[m // 2]["fraction"] == layout[m + m // 2]["fraction"] == 0.5
        for f in data["frames"]:
            v = f["voltage_mV"]
            near(sum(v) / len(v), -65)
            near(f["electrode_mV"], v[m // 2] - v[m + m // 2])
        errors.append(abs(data["frames"][-1]["electrode_mV"] - target))
    assert all(x > 5 * y for x, y in itertools.pairwise(errors)), errors
    return errors


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix_dir = tmp / "install"
    subprocess.run(
        [
            "cmake",
            "--install",
            Path(sys.argv[1]).resolve().parent,
            "--prefix",
            prefix_dir,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix_dir / "bin/biosphere"
    example = prefix_dir / "share/biosphere/examples/neuro-cable.json"
    doc = json.loads(example.read_bytes())
    evidence = {
        "fixture_sha256": hashlib.sha256(example.read_bytes()).hexdigest(),
        "decay": pair_decay(),
        "pulse_fC": driven(),
        "dense_max_error_mV": branch(),
        "mesh_errors_mV": mesh(),
    }
    for key, value, reason in [
        ("radius", [0, "um"], "positive geometry"),
        ("length", [1, "mm"], "in um"),
        ("leak", [-1, "nS"], "nonnegative leak"),
        ("id", 10, "distinct"),
        ("parent", 99, "connected tree"),
        ("parent", None, "one root"),
    ]:
        bad = deepcopy(doc)
        bad["segments"][1][key] = value
        run(bad, error=reason)
    singular = deepcopy(doc)
    for segment in singular["segments"]:
        segment["capacitance"] = [1e-30, "pF"]
    run(singular, error="pivot")
    run(dict(doc, subdivisions=2), error="odd subdivisions")
    run(
        dict(doc, electrode=dict(doc["electrode"], start_us=1)),
        error="aligned electrode",
    )
    run(
        dict(doc, electrode=dict(doc["electrode"], site=99)), error="existing electrode"
    )
    run(dict(doc, precision="fp32"), error="FP64")
    run(
        dict(doc, subdivisions=255, clock=dict(doc["clock"], interval_us=1)),
        error="bounded trace",
    )
    if len(sys.argv) == 3:
        with Path(sys.argv[2]).open("x") as out:
            json.dump(evidence, out, indent=2)
            out.write("\n")
