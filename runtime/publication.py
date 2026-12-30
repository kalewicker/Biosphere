"""Atomic publication and deterministic replay for single-report projects."""

import os

from .plan import encode, require


def publish_report(action, out, result, label):
    payload = encode(result) + "\n"
    report = out / "report.json"
    require(
        not out.is_symlink() and not report.is_symlink(), f"Unexpected {label.lower()} output link"
    )
    if action == "verify" or (action == "resume" and report.exists()):
        require(report.read_text() == payload, f"{label} replay mismatch")
        return
    require(action in ("run", "resume"), f"Unknown {label.lower()} operation")
    out.mkdir(exist_ok=action == "resume")
    staging = out / "report.pending"
    if action == "resume":
        staging.unlink(missing_ok=True)
    with staging.open("x") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(staging, report)
    fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
