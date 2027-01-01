"""SYS26. Exercise an offline installation and reconcile native operation coverage."""

import argparse
import hashlib
import json
import platform
import re
import struct
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "compute/operations/catalog.json"
FORMAT = "biosphere.hardware.v1"
ENGINES = ("life", "field", "hypergraph")
BACKENDS = ("cpu", "metal", "cuda", "rocm")
FIXTURES = {
    "life": "life",
    "field": "gray-scott",
    "swap_middle": "hypergraph",
    "double_live": "growth",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def run(*args):
    return subprocess.check_output(args, text=True, timeout=180).strip()


def contract():
    cat = read(CATALOG)
    ops = cat["operations"]
    require(
        set(cat["profiles"]) == set(FIXTURES)
        and {op for group in cat["profiles"].values() for op in group} == set(ops),
        "incomplete catalog",
    )
    paths = {f"examples/{name}.yaml" for name in FIXTURES.values()}
    for op in ops.values():
        require(
            set(op["implementations"]) == set(BACKENDS) and (ROOT / op["reference"]).exists(),
            "incomplete operation declaration",
        )
        paths.update(op["vectors"])
    return {"catalog": sha(CATALOG), "vectors": {name: sha(ROOT / name) for name in sorted(paths)}}


def host():
    info = {
        "system": platform.system(),
        "kernel": platform.release(),
        "machine": platform.machine(),
    }
    if info["system"] == "Darwin":
        info.update(
            build=run("sw_vers", "-buildVersion"),
            os=platform.mac_ver()[0],
            cpu=run("sysctl", "-n", "machdep.cpu.brand_string"),
        )
    elif info["system"] == "Linux":
        model = re.search(
            r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.MULTILINE
        )
        info.update(
            os=platform.freedesktop_os_release()["PRETTY_NAME"],
            cpu=model[1] if model else platform.processor(),
        )
    elif info["system"] == "Windows":
        import winreg

        key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as processor:
            model = winreg.QueryValueEx(processor, "ProcessorNameString")[0].strip()
        info.update(os=platform.version(), cpu=model)
    else:
        info.update(os=platform.version(), cpu=platform.processor())
    return info


def driver(backend):
    if backend == "metal":
        raw = run("ioreg", "-r", "-c", "AGXAccelerator", "-d", "1")
        names = re.findall(r'"CFBundleIdentifier" = "(com.apple.AGX[A-Za-z0-9]+)"', raw)
        require(len(names) == 1, "cannot uniquely identify the active Apple GPU driver")
        plist = (
            Path("/System/Library/Extensions")
            / (names[0].split(".")[-1] + ".kext")
            / "Contents/Info.plist"
        )
        require(
            run("plutil", "-extract", "CFBundleIdentifier", "raw", plist) == names[0],
            "wrong driver bundle",
        )
        return names[0] + " " + run("plutil", "-extract", "CFBundleVersion", "raw", plist)
    module = "nvidia" if backend == "cuda" else "amdgpu"
    for field in ("version", "srcversion"):
        path = Path("/sys/module") / module / field
        if path.is_file():
            return f"{module} {field} {path.read_text().strip()}"
    raise ValueError("missing loaded driver identity")


def collect(build, backend, result, tmp):
    kit = tmp / "kit"
    prefix = tmp / "installed"
    run(sys.executable, ROOT / "scripts/offline.py", "pack", build, kit)
    run(sys.executable, kit / "setup.py", "install", prefix)
    marker = prefix / "biosphere-package.json"
    package = read(marker)
    result.update(
        package_sha256=sha(marker), build=package["build"], contract=contract(), host=host()
    )
    exercise(prefix, backend, result, tmp)
    run(sys.executable, kit / "setup.py", "remove", prefix)


def installed_windows(prefix, result, tmp):
    require(platform.system() == "Windows", "Windows installation required")
    doctor = prefix / "bin/biosphere-doctor.py"
    report = json.loads(run(sys.executable, "-I", "-B", doctor))
    require(set(ENGINES) <= set(report["cpu_preflight"]), "missing installed CPU workers")
    inventory = read(prefix / "inventory.json")
    metadata = (prefix / "share/biosphere/build-info.json").read_bytes().decode("utf-8")
    result.update(
        package_sha256=digest(inventory),
        inventory=inventory,
        build=json.loads(metadata),
        build_metadata=metadata,
        contract=contract(),
        host=host(),
    )
    exercise(prefix, "cpu", result, tmp)


def exercise(prefix, backend, result, tmp):
    binaries = prefix / "bin"
    ext = ".exe" if sys.platform == "win32" else ""
    cli = binaries / ("biosphere" + ext)
    cat = read(CATALOG)
    require(
        json.loads(run(cli, "operations")) == cat
        and sha(prefix / "share/biosphere/operations/catalog.json") == sha(CATALOG),
        "package and checkout operations differ",
    )
    binary = result["binaries"] = {"biosphere": sha(cli)}
    if backend != "cpu":
        probe = binaries / ("biosphere-probe-" + backend + ext)
        binary["probe"] = sha(probe)
        response = subprocess.run([probe], capture_output=True, timeout=30, check=False)
        result["probe"] = json.loads(response.stdout)
        require(response.returncode == 0, "device probe failed")
        result["driver"] = driver(backend)
    plans = result["plans"] = {}
    for key, name in FIXTURES.items():
        text = (ROOT / f"examples/{name}.yaml").read_text()
        recipe = tmp / (name + ".yaml")
        recipe.write_text(text.replace("backend: cpu", "backend: " + backend))
        plan = json.loads(run(cli, "plan", recipe))
        plans[key] = {
            "placement": plan["placement"],
            "mode": plan["recipe"]["execution"]["numeric_mode"],
        }
    results = result["tests"] = {}
    for engine in ENGINES:
        suffix = "" if backend == "cpu" else "-" + backend
        worker = binaries / ("biosphere-" + engine + suffix + ext)
        binary[engine] = sha(worker)
        output = tmp / (engine + ".json")
        run(
            sys.executable,
            "-I",
            "-B",
            ROOT / f"tests/contract/{engine}.py",
            cli,
            worker,
            backend,
            output,
        )
        results[engine] = read(output)
    result["date"] = datetime.now(timezone.utc).isoformat()
    validate(result)


def matches_contract(row):
    expected = contract()
    if row["contract"] == expected:
        return True
    # The original POSIX harness omitted executable suffixes and relied on
    # SQLite connection finalization. Only accept this exact revision pair.
    if row["host"]["system"] not in ("Darwin", "Linux"):
        return False
    for name, current, original in (
        (
            "life",
            "bdc9426c046f32db6cf896247a3b557216dd9b3b13a6147f134f9156f094589a",
            "e0c929ac0517f6e8b031279ac2eb8038d7a7498864028ad5a41c7684614c9d8d",
        ),
        (
            "field",
            "07ed49410703d1bebf78aa8dc4fa6072020642443decec12711b958b2a4d340b",
            "7bb11c2ce475176015237a1fc33a8ef8c6a65bdc091906175e31bd9dbc1a8003",
        ),
    ):
        path = f"tests/contract/{name}.py"
        if expected["vectors"][path] != current:
            return False
        expected["vectors"][path] = original
    return row["contract"] == expected


def validate(row):
    require(
        row["format"] == FORMAT and matches_contract(row),
        "different qualification contract",
    )
    backend = row["backend"]
    build = row["build"]
    host_info = row["host"]
    cpu = backend == "cpu"
    require(
        backend in BACKENDS
        and host_info["system"] == build["platform"]
        and host_info["machine"] == build["processor"]
        and build["compiler"]
        and all(host_info[k] for k in ("kernel", "cpu", "os"))
        and datetime.fromisoformat(row["date"]).tzinfo,
        "incomplete host record",
    )
    require(
        all(
            re.fullmatch("[a-f0-9]{64}", v)
            for v in [row["package_sha256"], *row["binaries"].values()]
        )
        and set(row["binaries"]) == {"biosphere", *ENGINES} | (set() if cpu else {"probe"}),
        "missing package or binary identity",
    )
    device = "host CPU"
    if host_info["system"] == "Windows" and cpu:
        inventory = row["inventory"]
        metadata = row["build_metadata"]
        require(
            digest(inventory) == row["package_sha256"]
            and json.loads(metadata) == build
            and hashlib.sha256(metadata.encode()).hexdigest()
            == inventory["core"]["share/biosphere/build-info.json"]
            and inventory["core"]["share/biosphere/operations/catalog.json"] == sha(CATALOG)
            and inventory["core"]["bin/biosphere.exe"] == row["binaries"]["biosphere"]
            and all(inventory[k][f"bin/biosphere-{k}.exe"] == row["binaries"][k] for k in ENGINES)
            and build["build_type"] == "Release",
            "different Windows installation",
        )
    if not cpu:
        probe = row["probe"]
        device = probe["device"]
        require(
            build["probe"] == backend == probe["backend"]
            and device
            and device != "host CPU"
            and row["driver"]
            and probe["compiler"]
            and probe["architecture"]
            and probe["sdk"]
            and probe["status"] == "passed"
            and probe["operation"] == "affine_u32"
            and (probe["length"], probe["groups"], probe["group_width"]) == (257, 5, 64)
            and probe["output"] == [3 * i + 7 for i in range(257)],
            "invalid accelerator probe",
        )
        if backend == "metal":
            require(
                host_info["system"] == "Darwin"
                and host_info["build"] in probe["os"]
                and probe["architecture"].startswith("Apple"),
                "unmatched Metal probe",
            )
        else:
            require(probe["driver"] > 0 and probe["runtime"] > 0, "missing runtime versions")
    cat = read(CATALOG)
    for profile, required in cat["profiles"].items():
        engine = profile if profile in ENGINES else "hypergraph"
        plan = row["plans"][profile]
        place = plan["placement"]
        body = {k: v for k, v in place.items() if k != "sha256"}
        require(
            hashlib.sha256(
                json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            ).hexdigest()
            == place["sha256"],
            "damaged placement",
        )
        require(
            plan["mode"] == "reference"
            and place["policy"] == "require"
            and place["required_operations"] == required
            and place["backend"] == backend
            and place["device"] == device
            and place["binary_sha256"] == row["binaries"][engine]
            and len(place["candidates"]) == 1
            and all(
                place["candidates"][0][k] == place[k]
                for k in ("backend", "device", "binary_sha256")
            )
            and set(required) <= set(place["candidates"][0]["operations"]),
            "different provider, mode or operation set",
        )
    tests = row["tests"]
    for key in ENGINES:
        require(
            tests[key]["backend"] == backend
            and tests[key]["worker_sha256"] == row["binaries"][key],
            "different tested worker",
        )
    life, field, graph = (tests[key] for key in ENGINES)
    oracle = row["contract"]["vectors"]["tests/fixtures/expected.json"]
    require(life["oracle_sha256"] == field["oracle_sha256"] == oracle, "different test oracle")
    require(
        life["status"] == "passed"
        and len(life["cases"]) == 8
        and {(c["treatment"], c["interval"], c["start"]) for c in life["cases"]}
        == {(t, i, s) for t in ("torus", "wall") for i in (1, 4) for s in (0, 12)},
        "missing Life cases",
    )
    reference = read(ROOT / "tests/fixtures/expected.json")
    for case in life["cases"]:
        name = case["treatment"]
        cells = bytearray(99)
        for x, y in reference[name][48]:
            cells[y * 11 + x] = 1
        header = struct.pack("<8sIIIQ", b"BSLIFE01", 11, 9, int(name == "torus"), 48)
        require(
            hashlib.sha256(header + cells).hexdigest() == case["final_grid_sha256"],
            "wrong final Life grid",
        )
        p = case["placement"]
        require(
            p["kernel"] == cat["operations"]["lattice.life.step.v1"]["implementations"][backend]
            and p["count_backend"] == backend
            and p["completed_steps"] == 48 - case["start"]
            and p["count_samples"] == 49 - case["start"]
            and case["grids_checked"] == (48 - case["start"]) // case["interval"] + 1
            and case["final_count"] == (5 if case["treatment"] == "torus" else 4),
            "invalid Life execution",
        )
        if not cpu:
            architecture = (
                "registry " + str(probe["registry_id"])
                if backend == "metal"
                else probe["architecture"]
            )
            require(p["architecture"] == architecture, "different probed GPU")
    bounds = read(ROOT / "tests/fixtures/field_bounds.json")
    require(
        field["bounds"] == bounds
        and field["f1"] == field["f2"] == "passed"
        and field["placement"]["completed_steps"] == 16
        and field["placement"]["kernel"] == "gray_scott"
        and field["restored_frames_exact"] == 13
        and [m["step"] for m in field["measurements"]] == bounds["steps"]
        and all(
            m["values"] == bounds["values_per_step"]
            and m["nonfinite"] == 0
            and m["first_violation"] is None
            and 0 <= m["max_bound_fraction"] <= 1
            for m in field["measurements"]
        ),
        "invalid Gray-Scott execution",
    )

    def graph_hash(edges, tick, rewrites, growth=False):
        ids = sorted(map(int, edges))
        state = struct.pack("<8sIIIII", b"BSHGRF01", growth, tick, ids[-1] + 1, rewrites, len(ids))
        for edge in ids:
            state += struct.pack("<4I", edge, *edges[str(edge)])
        return hashlib.sha256(state).hexdigest()

    require(
        graph["h1"]
        == {
            "0": graph_hash(reference["graph"]["input"], 0, 0),
            "1": graph_hash(reference["graph"]["output"], 1, 2),
        }
        and graph["restored_sha256"]
        == graph_hash({str(i): [0, 1, 2] for i in range(32, 64)}, 5, 31, True),
        "wrong canonical graph result",
    )
    require(
        graph["accepted"] == [[10, 20], [40, 50]]
        and graph["rejected"] == [[10, 30]]
        and graph["growth"] == [1, 2, 4, 8, 16]
        and graph["placement"]["kernel"] == "swap_middle"
        and graph["placement"]["dispatches"] == (1 if cpu else 4)
        and graph["growth_placement"]["kernel"] == "double_live"
        and graph["growth_placement"]["dispatches"] == 4,
        "invalid rewrite execution",
    )
    for p in [
        field["placement"],
        graph["placement"],
        graph["growth_placement"],
        *(c["placement"] for c in life["cases"]),
    ]:
        require(
            p["policy"] == "require" and p["device"] == device and p["runtime"],
            "different execution device",
        )


def load(path):
    receipt = read(path)
    row = receipt["record"]
    require(receipt["sha256"] == digest(row), "damaged hardware receipt")
    require(row["status"] == "passed", "unsuccessful hardware test")
    validate(row)
    return row


def matrix(rows):
    """Report measured operation coverage separately from release eligibility."""

    def devices(system, backend, machine=None):
        return [
            r
            for r in rows
            if r["host"]["system"] == system
            and r["backend"] == backend
            and (machine is None or r["host"]["machine"].lower() == machine)
        ]

    apple = devices("Darwin", "metal", "arm64")
    cuda = devices("Linux", "cuda") + devices("Windows", "cuda")
    amd = devices("Linux", "rocm")

    def families(group):
        return {r["probe"]["architecture"] for r in group}

    def model(group, word):
        return any(word in r["probe"]["device"] for r in group)

    coverage = {
        "macOS arm64 scalar": bool(devices("Darwin", "cpu", "arm64")),
        "Linux x86_64 scalar": bool(devices("Linux", "cpu", "x86_64")),
        "Windows scalar": bool(devices("Windows", "cpu")),
        "Metal M1 Pro": model(apple, "Apple M1 Pro"),
        "Metal two families": len(families(apple)) >= 2,
        "Linux CUDA": bool(devices("Linux", "cuda")),
        "Windows CUDA": bool(devices("Windows", "cuda")),
        "CUDA consumer": model(cuda, "GeForce"),
        "CUDA two architectures": len(families(cuda)) >= 2,
        "Linux AMD Radeon": model(amd, "Radeon"),
        "Linux AMD Instinct": model(amd, "Instinct"),
        "Windows AMD HIP": bool(devices("Windows", "rocm")),
    }
    return {
        "coverage": coverage,
        "missing": [key for key, value in coverage.items() if not value],
        "outside_scope": [
            "threaded CPU path",
            "full operation and device conformance",
            "SYS13 checkpoint matrix",
            "multi-host E11",
            "SYS27 endurance and benchmarks",
        ],
        "receipts": [
            {
                "backend": r["backend"],
                "host": r["host"],
                "device": r.get("probe", {}).get("device", r["host"]["cpu"]),
                "date": r["date"],
                "package_sha256": r["package_sha256"],
            }
            for r in rows
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("collect")
    capture.add_argument("build", type=Path)
    capture.add_argument("backend", choices=BACKENDS)
    capture.add_argument("output", type=Path)
    installed = commands.add_parser("windows-installed")
    installed.add_argument("prefix", type=Path)
    installed.add_argument("output", type=Path)
    installed.set_defaults(backend="cpu")
    check = commands.add_parser("matrix")
    check.add_argument("receipts", nargs="+", type=Path)
    check.add_argument("--require-coverage", action="store_true")
    args = parser.parse_args()
    if args.command == "matrix":
        report = matrix([load(p) for p in args.receipts])
        print(json.dumps(report, indent=2))
        return int(args.require_coverage and bool(report["missing"]))
    row = {"format": FORMAT, "backend": args.backend, "status": "failed"}
    with args.output.open("x") as out:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                if args.command == "windows-installed":
                    installed_windows(args.prefix.resolve(), row, Path(tmp))
                else:
                    collect(args.build.resolve(), args.backend, row, Path(tmp))
            row["status"] = "passed"
        except Exception as error:
            row["error"] = str(error)
            raise
        finally:
            json.dump({"record": row, "sha256": digest(row)}, out, sort_keys=True, indent=2)
            out.write("\n")
    print(args.output, row["status"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
