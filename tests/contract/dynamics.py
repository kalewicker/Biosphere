"""MET05 installed instrument, independent spatial oracle and E05 fork comparison."""

import hashlib
import itertools
import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, error=None):
    proc = subprocess.run([cli, *map(str, args)], capture_output=True, check=False, timeout=30)
    if error:
        assert proc.returncode and error in proc.stderr.decode() and not proc.stdout, proc
    else:
        assert proc.returncode == 0, proc.stderr
        return proc.stdout


def measure(root, *args, error=None):
    raw = call("project", "dynamics", root, *args, error=error)
    return json.loads(raw) if raw else None


def raster(sites, w=9, h=11):
    return bytes((i % w, i // w) in sites for i in range(w * h))


def exhaustive(d):
    # All five-frame histories on the three-site ring, including nonautonomous motion.
    words = list(itertools.product((0, 1), repeat=3))
    rotations = {a: [a, a[-1:] + a[:-1], a[1:] + a[:1]] for a in words}
    for seq in itertools.product(words, repeat=5):
        result = d.recurrence(list(map(bytes, seq)), 3, 1, True)["translation"]
        first = next((t for t in range(1, 5) if seq[t] in rotations[seq[0]]), None)
        assert result["first_return"] == first
        matches = [
            (lag, dx)
            for lag in (1, 2)
            for dx in (0, 1, -1)
            if all(rotations[seq[i]][dx] == seq[i + lag] for i in range(5 - lag))
        ]
        assert result["period"] == (matches[0][0] if matches else None)
        assert result["displacement"] == ([matches[0][1], 0] if matches else None)


def fixtures(d):
    # A translating point crosses both seams. Every possible displacement is checked independently.
    for w, h in [(9, 11), (11, 9)]:
        sites = [{((w - 1 + 2 * t) % w, (1 - t) % h)} for t in range(13)]
        frames = [raster(s, w, h) for s in sites]
        result = d.recurrence(frames, w, h, True)
        assert result["translation"]["displacement"] == [2, -1]
        assert result["translation"]["period"] == 1 and result["exact"]["period"] is None
        assert d.recurrence(frames, w, h, False)["translation"]["status"] == "unsupported"
        for dx in range(w):
            for dy in range(h):
                target = raster({((x + dx) % w, (y + dy) % h) for x, y in sites[0]}, w, h)
                assert d.shift(frames[0], w, dx, dy) == target
        shuffled = d.randomized_positions(frames, w, h, 17)
        assert shuffled == d.randomized_positions(frames, w, h, 17)
        assert all(sum(f) == 1 for f in shuffled)
        motion = d.recurrence(shuffled, w, h, True)
        assert motion["translation"]["first_return"] == 1
        assert motion["classification"] == "no_confirmed_recurrence"
        # Intervening phases matter even if all candidate cycle boundaries agree.
        frames[3] = frames[0]
        assert d.recurrence(frames, w, h, True)["translation"]["period"] is None
    blank = bytes(99)
    assert d.recurrence([blank] * 3, 9, 11, True)["classification"] == "stationary"
    pulses = [blank, raster({(0, 0)}), blank, raster({(1, 0)}), blank]
    assert d.recurrence(pulses, 9, 11, True)["translation"]["displacement"] == [1, 0]
    stripes = [raster({(i % 2, 0), (i % 2 + 2, 0)}, 4, 3) for i in range(5)]
    tied = d.recurrence(stripes, 4, 3, True)
    assert tied["classification"] == "ambiguous_translation" and tied["exact"]["period"] == 2
    assert tied["translation"]["displacement"] is None
    for seq, status in [
        ([1, 2], "insufficient_window"),
        ([1, 0, 4], "outside_band"),
        ([1, 8, 4], "outside_band"),
        ([1, 2, 4], "valid"),
    ]:
        g = d.response(seq, size=32, fit=[0, 3], band=[1, 8], tolerance=0, hold=2)["growth"]
        assert g["status"] == status
        assert math.isclose(g["slope"], math.log(2)) if status == "valid" else g["slope"] is None

    def recovery(seq):
        return d.response(seq, size=32, fit=[0, 3], band=[1, 8], tolerance=1, hold=2)["recovery"]

    result = recovery([1, 3, 1, 2, 0, 1, 4])
    assert result["departure"] == 1 and result["first_return"] == 4 and result["confirmed"] == 5
    assert recovery([1, 3, 1, 2, 0])["right_censored"]
    assert recovery([0, 1, 1])["status"] == "no_departure"


def native():
    life = tmp / "life"
    call("run", examples / "life.yaml", life)
    base = ["--at", 12, "--run", "torus"]
    policy = ["--fit", 0, 4, "--band", 1, 20, "--tolerance", 0, "--hold", 3]
    report = measure(life, *base, "--flip", 4, 3, *policy)
    assert report == measure(life, *base, "--flip", 4, 3, *policy)
    r = report["recurrence"]
    assert r["classification"] == "translated_periodic"
    assert r["exact"] == {"period": None, "first_return": None}
    assert r["translation"] == {
        "status": "valid",
        "first_return": 4,
        "period": 4,
        "displacement": [1, 1],
    }
    control = report["motion_control"]["recurrence"]
    assert control["translation"]["first_return"] == 4 and control["translation"]["period"] is None
    assert control["classification"] == "no_confirmed_recurrence"
    short = measure(life, *base, "--through", 16)["recurrence"]
    assert short["translation"]["first_return"] == 4 and short["translation"]["period"] is None
    fixed = measure(life, "--at", 12, "--run", "wall")
    assert (
        fixed["motion_control"]["status"]
        == fixed["recurrence"]["translation"]["status"]
        == "unsupported"
    )
    fork = tmp / "fork"
    call("fork", life, examples / "life-fork.json", fork)
    arms = {}
    for row in json.loads((fork / "reports/summary.json").read_bytes())["runs"]:
        output = fork / row["source"] / "output"
        arms[row["treatment"]] = [(output / f"{t}.life").read_bytes()[28:] for t in range(12, 49)]
    p = report["perturbation"]
    assert p["edit"] == {"site": 37, "old": 1, "new": 0}
    for role, expected in [
        ("control", report["trajectory_sha256"]),
        ("intervention", p["trajectory_sha256"]),
    ]:
        assert hashlib.sha256(b"".join(arms[role])).hexdigest() == expected
    assert p["unperturbed_sha256"] == [report["trajectory_sha256"]] * 2
    assert len(p["samples"]) == 37
    for t, sample in enumerate(p["samples"]):
        distance = sum(
            x ^ y for x, y in zip(arms["control"][t], arms["intervention"][t], strict=True)
        )
        assert sample == {"tick": 12 + t, "elapsed": t, "distance": distance, "unperturbed": [0, 0]}
    assert [s["distance"] for s in p["samples"][:4]] == [1, 1, 3, 3]
    assert math.isclose(p["growth"]["slope"], 0.4 * math.log(3))
    assert p["recovery"]["right_censored"]
    isolated = measure(life, *base, "--flip", 0, 0, *policy)["perturbation"]
    assert isolated["growth"]["slope"] is None and isolated["growth"]["status"] == "outside_band"
    assert isolated["recovery"]["first_return"] == 1 and isolated["recovery"]["confirmed"] == 3
    early = measure(life, *base, "--through", 14, "--flip", 0, 0, *policy)["perturbation"]
    assert (
        early["growth"]["status"] == "insufficient_window" and early["recovery"]["right_censored"]
    )
    child = tmp / "restore"
    call("restore", life, 12, child)
    restored = measure(child, *base, "--flip", 4, 3, *policy)
    assert restored["perturbation"] == p and restored["recurrence"] == r
    measure(life, *base, "--flip", 0, 0, error="supply --flip")
    measure(life, *base, "--flip", 11, 0, *policy, error="outside checkpoint")
    measure(life, "--run", "torus", "--at", 4, error="retained checkpoint")
    measure(life, *base, "--flip", 0, 0, *policy, "--band", 0, 4, error="invalid fit")
    oscillator = tmp / "oscillator.yaml"
    oscillator.write_text(
        (examples / "life.yaml")
        .read_text()
        .replace("[[1, 0], [2, 1], [0, 2], [1, 2], [2, 2]]", "[[3, 4], [4, 4], [5, 4]]")
    )
    call("run", oscillator, tmp / "blink")
    blink = measure(tmp / "blink", *base)["recurrence"]
    assert blink["classification"] == "anchored_periodic"
    assert blink["exact"]["period"] == blink["translation"]["period"] == 2
    assert blink["translation"]["displacement"] == [0, 0]
    at = life / "runs" / report["plan"]["source"]["run"] / "attempts/1/output/12.life"
    at.write_bytes(at.read_bytes()[:-1])
    measure(life, *base, error="replay mismatch")


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    sys.path.insert(0, str(examples.parent / "project-runtime"))
    from science.measurements import dynamics

    exhaustive(dynamics)
    fixtures(dynamics)
    native()
