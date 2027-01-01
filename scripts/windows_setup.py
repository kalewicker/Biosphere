"""Build a per-user x64 Inno Setup installer from two trusted CMake installs."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import offline

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "apps/windows"
EXAMPLES = {"life": "life", "field": "gray-scott", "hypergraph": "hypergraph"}
ENGINES = (*EXAMPLES, "neural", "rules", "projection", "trace")
ANALYSIS = [
    "bin/biosphere-analyze",
    "bin/biosphere-analyze.cmd",
    "include/biosphere_analysis.h",
    "lib/biosphere_analysis.lib",
    *(
        "share/biosphere/analysis/biosphere_analysis/" + name
        for name in (
            "biosphere_analysis.dll",
            "__init__.py",
            "__main__.py",
            "campaign.py",
            "histograms.py",
            "recordings.py",
            "regimes.py",
            "segments.py",
        )
    ),
]


def prepare(workers, sdk, stage):
    files = {"bin/biosphere-compile.exe": "core", "bin/biosphere.exe": "core"}
    files["share/biosphere/build-info.json"] = "core"
    files["share/biosphere/operations/catalog.json"] = "core"
    for name in ("walk", "stateful"):
        for suffix in ("yaml", "py"):
            files[f"share/biosphere/examples/live/{name}.{suffix}"] = "core"
    for engine in ENGINES:
        files[f"bin/biosphere-{engine}.exe"] = engine
    for engine, recipe in EXAMPLES.items():
        files[f"share/biosphere/examples/{recipe}.yaml"] = engine
    items = {}
    for prefix, expected in ((workers, files), (sdk, dict.fromkeys(ANALYSIS, "analysis"))):
        actual = {p for p, entry in offline.inventory(prefix).items() if entry != "directory"}
        offline.require(
            actual == set(expected), f"unexpected component inventory: {actual ^ set(expected)}"
        )
        for rel, component in expected.items():
            items[rel] = (prefix / rel, component)
    items.update(
        {
            "bin/biosphere-doctor.py": (ASSETS / "doctor.py", "core"),
            "README.txt": (ASSETS / "README.txt", "core"),
            "include/biosphere.h": (ROOT / "sdk/include/biosphere.h", "core"),
            "sample/observer.c": (ROOT / "sdk/templates/observer/plugin.c", "core"),
            "sample/manifest.json": (ROOT / "sdk/templates/observer/manifest.json", "core"),
            "sample/check.c": (ASSETS / "check.c", "core"),
            "sample/CMakeLists.txt": (ASSETS / "sample.cmake", "core"),
        }
    )
    manifest = {}
    lines = []

    def add(rel, component):
        path = stage / "payload" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        dest = str(Path(rel).parent).replace("/", "\\")
        directory = "{app}" if dest == "." else "{app}\\" + dest
        name = rel.replace("/", "\\")
        lines.append(
            f'Source: "payload\\{name}"; DestDir: "{directory}"; Components: {component}; Flags: ignoreversion'
        )
        return path

    for rel, (source, component) in sorted(items.items()):
        path = add(rel, component)
        shutil.copyfile(source, path)
        manifest.setdefault(component, {})[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    add("inventory.json", "core").write_text(json.dumps(manifest, sort_keys=True, indent=2))
    (stage / "payload.iss").write_text("\n".join(lines) + "\n")
    shutil.copyfile(ASSETS / "setup.iss", stage / "setup.iss")


def build(workers, sdk, output):
    offline.require(os.name == "nt", "build on Windows x64")
    compiler = (
        shutil.which("iscc") or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe"
    )
    output = offline.fresh(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        prepare(workers, sdk, stage)
        subprocess.run([compiler, "setup.iss"], cwd=stage, check=True)
        release = stage / "release"
        release.mkdir()
        setup = stage / "Biosphere-CPU-x64-dev.exe"
        setup.rename(release / setup.name)
        # On Windows rename fails if the destination exists, including an
        # empty directory. Keep the same-volume move and refuse races.
        release.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workers", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.workers, args.sdk, args.output)
