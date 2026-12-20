"""Native CPU recordings and portable, independent replay of the E10 profiles."""

import json
import struct
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

PROFILE = (Path(__file__).resolve().parents[2] / "examples/specimens-e10.json").read_bytes()
if (
    sha256(PROFILE).hexdigest()
    != "ffa9f1aa4c40f1a6c8c1e3c02f82bdb4482df5d9b2d0b4b2577bc747787e2e18"
):
    raise ValueError("changed E10-v1 profile")
CFG = json.loads(PROFILE)
L, F = CFG["life"], CFG["field"]
N = L["side"]
W, H = F["parameters"]["width"], F["parameters"]["height"]
RATES = tuple(F["parameters"][k] for k in ("diffusion_u", "diffusion_v", "feed", "kill"))
CELL = struct.Struct("<ff")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def life(initial, steps, bin_dir):
    require(len(initial) == N * N and max(initial) <= 1, "invalid Life state")
    if bin_dir is not None:
        raw = subprocess.check_output(
            [bin_dir / "biosphere-rules", "8", "12", str(steps)], input=initial, timeout=10
        )
        require(
            len(raw) == (steps + 1) * N * N and raw.startswith(initial) and max(raw) <= 1,
            "invalid Life recording",
        )
        return [raw[i : i + N * N] for i in range(0, len(raw), N * N)]
    result = [initial]
    for _ in range(steps):
        counts = [0] * (N * N)
        for i, v in enumerate(result[-1]):
            if v:
                y, x = divmod(i, N)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx or dy:
                            counts[(y + dy) % N * N + (x + dx) % N] += 1
        result.append(bytes(c == 3 or (c == 2 and v) for c, v in zip(counts, result[-1])))
    return result


def field_header(t):
    return struct.pack("<8s3I4f", b"BSGRAY01", W, H, t, *RATES)


def f32(v):
    return struct.unpack("<f", struct.pack("<f", v))[0]


def update(raw, t):
    """Round after each operation to mirror the noncontracting FP32 CPU stencil."""
    du, dv, feed, kill = map(f32, RATES)
    cells = list(CELL.iter_unpack(raw[36:]))
    output = bytearray(field_header(t))
    for i, (u, v) in enumerate(cells):
        y, x = divmod(i, W)
        ids = [y * W + (x - 1) % W, y * W + (x + 1) % W, (i - W) % (W * H), (i + W) % (W * H)]
        lap = []
        for channel, c in enumerate((u, v)):
            a, b, d, e = (cells[j][channel] for j in ids)
            lap.append(f32(f32(f32(f32(a + b) + d) + e) - 4 * c))
        reaction = f32(f32(u * v) * v)
        output += CELL.pack(
            f32(f32(u + f32(du * lap[0])) - reaction) + f32(feed * f32(1 - u)),
            f32(f32(v + f32(dv * lap[1])) + reaction) - f32(f32(feed + kill) * v),
        )
    return bytes(output)


def field(initial, start, bin_dir):
    require(
        len(initial) == 36 + 8 * W * H and initial.startswith(field_header(start)),
        "invalid field state",
    )
    if bin_dir is None:
        result = [initial]
        for t in range(start + 1, F["stop"] + 1):
            result.append(update(result[-1], t))
        return result
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "restore.field").write_bytes(initial)
        job = {
            "model": {"parameters": F["parameters"]},
            "backend": "cpu",
            "run_id": "e10",
            "attempt_id": "1",
            "stop": F["stop"],
            "record": {"snapshot_every": 1, "checkpoint_every": 4},
            "restore": {"tick": start, "sha256": digest(initial)},
        }
        path = root / "input.json"
        path.write_text(json.dumps(job))
        subprocess.run([bin_dir / "biosphere-field", path, root], check=True, timeout=10)
        trace = json.loads((root / "evidence.json").read_bytes())
        result = []
        for t in range(start, F["stop"] + 1):
            raw = (root / f"{t}.field").read_bytes()
            require(
                raw.startswith(field_header(t))
                and len(raw) == 36 + 8 * W * H
                and digest(raw) == trace["sha256"][str(t)],
                "field evidence mismatch",
            )
            result.append(raw)
        require(result[0] == initial, "field restore mismatch")
        return result


def sources(bin_dir):
    runs = {}
    for name, offsets in L["offsets"].items():
        pattern = L["beacon" if name == "beacon" else "glider"]
        initial = bytearray(N * N)
        for dx, dy in offsets:
            for x, y in pattern:
                initial[(y + dy) % N * N + (x + dx) % N] = 1
        runs[name] = life(bytes(initial), L["stop"], bin_dir)
    cells = [CELL.pack(1, 0)] * (W * H)
    for c in F["initial"]["cells"]:
        cells[c["y"] * W + c["x"]] = CELL.pack(c["u"], c["v"])
    runs["field"] = field(field_header(0) + b"".join(cells), 0, bin_dir)
    return runs
