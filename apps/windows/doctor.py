"""Check a trusted installation and optionally run the two-arm Life example."""

import argparse
import configparser
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def executable(name):
    return ROOT / "bin" / f"biosphere-{name}.exe"


def check():
    inventory = json.loads((ROOT / "inventory.json").read_bytes())
    config = configparser.ConfigParser()
    raw = (ROOT / "components.ini").read_bytes()
    config.read_string(raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else "utf-8-sig"))
    selected = {name.strip() for name in config["Biosphere"]["selected"].split(",")}
    if "core" not in selected or selected - inventory.keys():
        raise ValueError("invalid component selection")
    for component, files in inventory.items():
        for rel, expected in files.items():
            path = ROOT / rel
            if path.is_symlink() or path.exists() != (component in selected):
                raise ValueError(f"unexpected or missing component file: {rel}")
            if component in selected and sha(path.read_bytes()) != expected:
                raise ValueError(f"modified component file: {rel}")
    probes = {}
    for name in sorted(selected & {"life", "field", "hypergraph"}):
        probe = json.loads(
            subprocess.check_output(
                [executable(name), "--preflight", "cpu", "16", "16"], timeout=30
            )
        )
        if probe["backend"] != "cpu" or probe["device"] != "host CPU" or not probe["operations"]:
            raise ValueError(f"{name} CPU preflight failed")
        probes[name] = probe["operations"]
    return {"components": sorted(selected), "cpu_preflight": probes}


def example(destination):
    destination = destination.resolve()
    if destination.is_relative_to(ROOT):
        raise ValueError("choose an output outside the installation")
    worker = executable("life")
    recipe = ROOT / "share/biosphere/examples/life.yaml"
    plan = json.loads(subprocess.check_output([executable("compile"), recipe], timeout=30))
    destination.mkdir()
    counts = {}
    for row in plan["jobs"]:
        arm = row["treatment"]
        if arm not in ("torus", "wall"):
            raise ValueError("unexpected treatment")
        folder = destination / arm
        out = folder / "output"
        out.mkdir(parents=True)
        job = {
            "protocol": 1,
            "backend": "cpu",
            "binary_sha256": sha(worker.read_bytes()),
            "model": plan["models"][row["model_sha256"]],
            "record": plan["recipe"]["record"],
            "stop": plan["recipe"]["execution"]["stop"]["at"],
            "seed": row["seed"],
            "run_id": row["run_id"],
        }
        job["attempt_id"] = sha(json.dumps(job, sort_keys=True, separators=(",", ":")).encode())
        request = folder / "input.json"
        request.write_text(json.dumps(job))
        subprocess.run([worker, request, out], check=True, timeout=120)
        result = json.loads((out / "result.json").read_bytes())
        evidence = json.loads((out / "evidence.json").read_bytes())
        frame = (out / "48.life").read_bytes()
        if sha(frame) != evidence["sha256"]["48"] or sum(frame[28:]) != result["value"]:
            raise ValueError("final checkpoint mismatch")
        counts[arm] = result["value"]
    if counts != {"torus": 5, "wall": 4}:
        raise ValueError(f"unexpected Life endpoints: {counts}")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--life", type=Path, help="new output folder for the offline example")
    args = parser.parse_args()
    try:
        report = check()
        if args.life:
            if "life" not in report["components"]:
                raise ValueError("Life component is not installed")
            report["life"] = example(args.life)
        print(json.dumps(report, indent=2))
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Biosphere diagnostic: {exc}")
