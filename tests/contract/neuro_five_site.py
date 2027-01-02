"""Installed five-site reader and rejection tests using synthetic data only."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

MANIFEST = "c2833c44658287a6169138f0477d5c0e6b1a53781626e45cdc57920f2ab91192"
CALIBRATION = "0e30e48fef2c2e195fa2bdcd6084ec85d74c9823544b6e927f21e14828f7694b"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def launch(
    source,
    *options,
    manifest=MANIFEST,
    calibration=CALIBRATION,
    synthetic=True,
    error=None,
):
    args = [
        prefix / "bin/biosphere",
        "project",
        "five-site",
        source,
        "--manifest-sha256",
        manifest,
        "--calibration-sha256",
        calibration,
        *options,
    ]
    if synthetic:
        args.append("--synthetic")
    p = subprocess.run(args, text=True, capture_output=True, check=False, timeout=20)
    if error is not None:
        assert p.returncode == 2 and not p.stdout and error in p.stderr, p.stderr
        return None
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def variant(filename, edit):
    directory = Path(folder) / str(len(trials))
    trials.append(directory)
    shutil.copytree(example, directory)
    file = directory / filename
    content = json.loads(file.read_bytes())
    edit(content)
    file.write_text(json.dumps(content))
    manifest = directory / "manifest.json"
    if file != manifest:
        m = json.loads(manifest.read_bytes())
        m["files"][filename] = digest(file)
        manifest.write_text(json.dumps(m))
    return directory, digest(manifest)


def before_trace(filename, edit, message):
    directory, pin = variant(filename, edit)
    opened = []

    def observe(root, name, expected):
        opened.append(name)
        return read(root, name, expected)

    with patch.object(bridge, "read", observe):
        try:
            bridge.playback(directory, pin, CALIBRATION, synthetic=True)
        except ValueError as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError("accepted invalid metadata")
    assert opened in (["manifest.json"], ["manifest.json", "protocol.json"]), opened
    launch(directory, manifest=pin, error=message)


with TemporaryDirectory() as folder:
    prefix = Path(folder) / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(prefix / "share/biosphere/project-runtime"))
    from engines.neural import five_site as bridge

    read = bridge.read
    example = prefix / "share/biosphere/examples/five-site-synthetic"
    trials = []
    sentinel = example / "sealed.json"
    sentinel.write_text("synthetic sentinel")
    initial = {p.name: (digest(p), p.stat().st_mtime_ns) for p in example.iterdir()}
    assert digest(example / "manifest.json") == MANIFEST
    recorded = json.loads((example / "trace.json").read_bytes())
    opened = []

    def watch(root, name, expected):
        opened.append(name)
        return read(root, name, expected)

    with (
        patch.object(bridge, "read", watch),
        patch.object(os, "scandir", side_effect=AssertionError),
        patch.object(os, "listdir", side_effect=AssertionError),
    ):
        loaded = bridge.playback(example, MANIFEST, CALIBRATION, synthetic=True)
    assert opened == [
        "manifest.json",
        "protocol.json",
        "calibration.json",
        "trace.json",
    ]
    assert loaded == launch(example)
    assert loaded["mode"] == "recorded_trace_only" and loaded["trace"] == recorded
    assert list(loaded["site_index"]) == recorded["site_order"]
    assert (
        loaded["total_samples_per_copy"] == 4 and loaded["manifest_sha256"] == MANIFEST
    )
    sample = launch(example, "--sample", "1")
    assert [c["samples"] for c in sample["trace"]["copies"]] == [
        [c["samples"][1]] for c in recorded["copies"]
    ]
    assert [c["samples"][0]["voltage_mV"][0] for c in sample["trace"]["copies"]] == [
        -75,
        -74,
    ]
    launch(example, synthetic=False, error="study partition")
    launch(example, manifest="0" * 64, error="manifest.json digest")
    launch(example, calibration="0" * 64, error="independent calibration pin")
    launch(example, "--sample", "4", error="sample index")
    before_trace(
        "manifest.json",
        lambda m: m["files"].update({"sealed.json": "0" * 64}),
        "exact inclusion",
    )
    before_trace(
        "manifest.json",
        lambda m: m.update(allow_full_cell_holdout=True),
        "sealed holdout",
    )
    before_trace(
        "manifest.json", lambda m: m.update(permit_new_integration=True), "read-only"
    )
    before_trace(
        "manifest.json", lambda m: m.update(role="full_cell_holdout"), "study partition"
    )
    before_trace("manifest.json", lambda m: m.update(files={}), "exact inclusion")
    before_trace(
        "calibration.json",
        lambda c: c["coefficients"].update(gain=5),
        "independent calibration",
    )
    before_trace("protocol.json", lambda p: p["units"].update(voltage="V"), "unit map")
    before_trace("protocol.json", lambda p: p.update(voltage_clamp=True), "preparation")
    before_trace(
        "protocol.json", lambda p: p["sites"][0].pop("balance_pA"), "site fields"
    )
    before_trace(
        "protocol.json",
        lambda p: p["observers"].update(parent_mean_ms=30),
        "observer windows",
    )
    for edit, reason in [
        (
            lambda t: t["site_order"].__setitem__(
                slice(1, 3), ["branch_b", "branch_a"]
            ),
            "site order",
        ),
        (lambda t: t.update(calibration_sha256="0" * 64), "calibration binding"),
        (lambda t: t.update(role="full_cell_holdout"), "trace partition"),
        (
            lambda t: t["copies"][0]["schedule"][0].update(future_reward=1),
            "input fields",
        ),
        (lambda t: t["copies"][0]["samples"][-1].update(time_ms=31), "copy clocks"),
        (lambda t: t["copies"][0].update(level_index=True), "level"),
        (lambda t: t["copies"][0].update(action_probability=0.5), "probability sum"),
        (lambda t: t["copies"][0].update(weight=[float("nan")] * 5), "finite scalar"),
    ]:
        directory, pin = variant("trace.json", edit)
        launch(directory, "--sample", "0", manifest=pin, error=reason)
    directory, pin = variant(
        "calibration.json", lambda c: c["coefficients"].update(gain=7)
    )
    launch(
        directory,
        manifest=pin,
        calibration=digest(directory / "calibration.json"),
        error="calibration binding",
    )
    directory, pin = variant("protocol.json", lambda p: p["sites"].reverse())
    launch(directory, manifest=pin, error="calibration provenance")
    for mode in ("duplicate", "tamper", "symlink", "hardlink", "fifo"):
        directory, pin = variant("manifest.json", lambda m: None)
        file = directory / "trace.json"
        if mode == "duplicate":
            manifest = directory / "manifest.json"
            manifest.write_text('{"role":"synthetic",' + manifest.read_text()[1:])
            launch(directory, manifest=digest(manifest), error="duplicate JSON key")
        elif mode == "tamper":
            file.write_bytes(file.read_bytes() + b" ")
            launch(directory, manifest=pin, error="trace.json digest")
        else:
            file.unlink()
            if mode == "symlink":
                file.symlink_to(example / "trace.json")
            elif mode == "hardlink":
                os.link(directory / "sealed.json", file)
            else:
                os.mkfifo(file)
            launch(directory, manifest=pin, error="error:")
    assert initial == {
        p.name: (digest(p), p.stat().st_mtime_ns) for p in example.iterdir()
    }
