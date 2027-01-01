"""Build a native Debian CPU package and matching optional desktop integration."""

import argparse
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import offline

ASSETS = Path(__file__).resolve().parents[1] / "apps/linux"


def control(root, name, version, arch, dependencies, summary):
    folder = root / "DEBIAN"
    folder.mkdir()
    (folder / "control").write_text(
        f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
        "Section: science\nPriority: optional\n"
        "Maintainer: Biosphere contributors <kalewicker@users.noreply.github.com>\n"
        "Homepage: https://github.com/kalewicker/Biosphere\n"
        f"Depends: {dependencies}\nDescription: {summary}\n"
    )


def desktop(root, version):
    for source, dest, mode in [
        ("biosphere-studio", "bin/biosphere-studio", 0o755),
        ("biosphere-studio.desktop", "share/applications/biosphere-studio.desktop", 0o644),
        ("README", "share/doc/biosphere-studio/README", 0o644),
    ]:
        path = root / "usr" / dest
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ASSETS / source, path)
        path.chmod(mode)
    control(
        root,
        "biosphere-studio",
        version,
        "all",
        f"biosphere (= {version}), python3-venv, zenity, libegl1, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-xinerama0",
        "Desktop launcher for Biosphere Studio (requires user Qt environment)",
    )


def dependencies(work, prefix):
    # Resolve the libraries used by every installed ELF worker on this distribution.
    (work / "debian").mkdir()
    (work / "debian/control").write_text(
        "Source: biosphere\nSection: science\n\nPackage: biosphere\nArchitecture: any\n"
    )
    binaries = []
    for path in sorted(prefix.rglob("*")):
        if path.is_file():
            with path.open("rb") as handle:
                if handle.read(4) == b"\x7fELF":
                    binaries.append("-e" + str(path.relative_to(work)))
    offline.require(binaries, "no Linux binaries")
    output = subprocess.check_output(["dpkg-shlibdeps", "-O", *binaries], cwd=work, text=True)
    key, _, value = output.strip().partition("=")
    offline.require(
        key == "shlibs:Depends" and value and "\n" not in value, "missing library dependencies"
    )
    return value


def package(kit, destination):
    offline.require(platform.system() == "Linux", "build on Linux")
    kit = kit.resolve(strict=True)
    receipt = offline.check_kit(kit)
    build = receipt["build"]
    offline.require(build["platform"] == "Linux" and build["probe"] == "", "use a Linux CPU kit")
    offline.require(re.fullmatch(r"\d+\.\d+\.\d+(-dev)?", build["biosphere"]), "unexpected version")
    version = build["biosphere"].replace("-dev", "~dev") + "-1"
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    offline.require(
        {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine()) == arch,
        "use a native amd64 or arm64 host",
    )
    offline.require(
        not destination.resolve().is_relative_to(kit), "choose an output outside the kit"
    )
    destination = offline.fresh(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        work = Path(tmp)
        out = work / "packages"
        out.mkdir()
        core = work / "core"
        prefix = core / "opt/biosphere"
        shutil.copytree(kit / "payload", prefix, symlinks=True)
        offline.require(offline.inventory(prefix) == receipt["files"], "kit changed during copy")
        link = core / "usr/bin/biosphere"
        link.parent.mkdir(parents=True)
        link.symlink_to("/opt/biosphere/bin/biosphere")
        control(
            core,
            "biosphere",
            version,
            arch,
            "python3 (>= 3.10), " + dependencies(work, prefix),
            "Biosphere headless CPU simulation and project tools",
        )
        ui = work / "desktop"
        desktop(ui, version)
        subprocess.run(
            ["desktop-file-validate", ui / "usr/share/applications/biosphere-studio.desktop"],
            check=True,
        )
        for root in (core, ui):
            subprocess.run(["dpkg-deb", "--root-owner-group", "--build", root, out], check=True)
        offline.publish(out, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        package(args.kit, args.destination)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
