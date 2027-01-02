"""Synthetic controls for the installed recorded-score importer. No private data."""

import io
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("accepted invalid record")


with TemporaryDirectory() as folder:
    root = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    sys.path.insert(0, str(root / "share/biosphere/project-runtime"))
    from engines.neural import learning_archive as reader

    assert len(reader.inventory()) == 181 and len(reader.inputs()) == 22
    buf = struct.pack("<2d", 0.125, 0.875)
    header = b"{'descr': '<f8', 'fortran_order': False, 'shape': (2,), }\n"
    raw = b"\x93NUMPY\x01\x00" + struct.pack("<H", len(header)) + header + buf
    spec = {"shape": [2], "dtype": "<f8", "sha256": reader.sha(buf)}
    assert reader.payload(raw, spec) == buf
    rejects(reader.payload, raw[:-1], spec)
    rejects(reader.payload, raw, dict(spec, dtype="|O"))
    rejects(reader.payload, raw, dict(spec, shape=[1, 2]))
    rejects(reader.payload, raw, dict(spec, sha256="0" * 64))
    rows = [0.5] * (18 * 96 * 2 * 3 * 2)
    rows[12:24] = [0.75] * 12
    rows[96 * 12 + 11] = 1
    packed = struct.pack(f"<{len(rows)}d", *rows)
    views = reader.means(packed, 3)
    assert views[0]["intact"][0][0] == 0.5 + 0.25 / 96
    assert views[2]["frozen"][1][1] == 0.5 + 0.5 / 96
    assert views[1]["frozen"][1][1] == 0.5
    delta, contrast = reader.difference(views[0], views[2])
    assert abs(delta - 0.5 / 96) < 1e-12 and delta == contrast
    rejects(reader.means, struct.pack("<d", float("nan")) + packed[8:], 3)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("unexpected", b"x")
    path = root / "demo.zip"
    path.write_bytes(out.getvalue())
    for pin, reason in [
        ("0" * 64, "archive pin"),
        (reader.sha(out.getvalue()), "unexpected"),
    ]:
        result = subprocess.run(
            [
                root / "bin/biosphere",
                "project",
                "learning-062",
                path,
                root / "absent.md",
                "--archive-sha256",
                pin,
                "--freeze-sha256",
                "0" * 64,
            ],
            check=False,
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert (
            result.returncode == 2 and not result.stdout and reason in result.stderr
        ), result.stderr
