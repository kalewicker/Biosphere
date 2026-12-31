"""LIB05. Run the same bounded examples from Studio and the CLI."""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import family_budget
from .family_controls import CONTROLS, estimate, variants
from .plan import ROOT, encode, require

NATIVE = {"SUB01": "life", "SUB02": "field", "SUB04": "hypergraph"}
PROVIDERS = {
    **NATIVE,
    "SUB03": "graph",
    "SUB05": "particle",
    "SUB06": "agent",
    "SUB07": "token",
    "SUB08": "vm",
    "SUB09": "neural",
    "SUB10": "recursive",
    "SUB11": "mesh",
    "SUB12": "symbolic",
}
BUNDLE = ROOT / "examples/families"

# Family, inputs and expected observations. Only fixed commands can be launched.
CASES = {
    "SUB01": ("Lattice", ("life.yaml",), {"ticks": 48, "final populations": [4, 5]}),
    "SUB02": ("Field", ("gray-scott.yaml",), {"final center (6 decimals)": [0.988522, 0.00515]}),
    "SUB03": (
        "Graph",
        ("graph.json",),
        {"incoming by vertex": {"8": 0, "9": 3, "10": 1}, "link visits": 4},
    ),
    "SUB04": ("Hypergraph", ("hypergraph.yaml",), {"candidates": 3, "accepted": 2}),
    "SUB05": ("Particle", ("particles.json",), {"tick": 12, "frames": 13, "last pairs": 1}),
    "SUB06": ("Agent", ("agents.json",), {"transfers": [2, 1], "births": 1}),
    "SUB07": ("Abstract chemistry", ("tokens.json",), {"join requests": 3, "joins": 2}),
    "SUB08": (
        "Virtual machine",
        ("vm-copy.json", "vm-commit.json"),
        {"pause": "quota", "child tape": [9, 1, 0, 255]},
    ),
    "SUB09": ("Neural", ("sparse-neural.json",), {"activity": [[0.0, 0.5], [-0.5, 0.0]]}),
    "SUB10": (
        "Recursive",
        ("recursive.json",),
        {"stop": "node_cap", "unique nodes": 17, "visits": 493},
    ),
    "SUB11": (
        "Mesh",
        ("mesh.json",),
        {"tick": 4, "areas": [1.0], "failure": None, "first vertex": [1.0, 2.0]},
    ),
    "SUB12": ("Symbolic", ("symbolic.json",), {"reason": "normal", "reductions": 1, "work": 20}),
}


def inventory():
    locks = json.loads((BUNDLE / "locks.json").read_bytes())
    if set(CASES) != {f"SUB{i:02}" for i in range(1, 13)} or set(locks) != {
        name for _, names, _ in CASES.values() for name in names
    }:
        raise ValueError("incomplete family catalog")
    return [
        {
            "id": key,
            "family": title,
            "inputs": {name: locks[name] for name in names},
            "expected": expected,
            "control": CONTROLS[key][0],
            "null_expected": CONTROLS[key][1],
        }
        for key, (title, names, expected) in CASES.items()
    ]


def command(key, source, backend):
    if key in NATIVE:
        return "run", source, "output"
    if backend != "cpu":
        if key == "SUB10":
            return "recursive", source, "output", "--backend", backend
        if key in ("SUB06", "SUB07", "SUB11", "SUB12"):
            return "project", source.stem, source, "--backend", backend
        return "substrate", source, "--backend", backend
    if key == "SUB10":
        return "recursive", source, "output"
    if key in ("SUB06", "SUB07", "SUB11", "SUB12"):
        return "project", source.stem, source
    return "substrate", source


def call(binary, tmp, *args, code=0, rejection=None):
    p = subprocess.run(
        [binary / "biosphere", *args], cwd=tmp, capture_output=True, timeout=30, check=False
    )
    error = p.stderr.decode(errors="replace").strip().split("\n")[-1]
    require(p.returncode == code, f"{args[0]} expected exit {code}, got {p.returncode} {error}")
    if rejection:
        require(
            error.endswith(": " + rejection) and not p.stdout and not (tmp / "output").exists(),
            f"unexpected rejection {error}",
        )
        return error
    return p.stdout


def measure(key, r, data):
    if key in ("SUB01", "SUB02"):
        params = data["model"]["parameters"]
        cells = params["width"] * params["height"]
    if key == "SUB01":
        life = r["life"]
        rows = [
            {
                "tick": i,
                **{
                    run["treatment"]: trace["counts"][i]
                    for run, trace in zip(r["runs"], life, strict=True)
                },
            }
            for i in range(len(life[0]["counts"]))
        ]
        endpoint = {
            "ticks": life[0]["dispatches"],
            "final populations": sorted(row["counts"][-1] for row in life),
        }
        return endpoint, rows, sum(t["dispatches"] for t in life) * cells
    if key == "SUB02":
        field = r["field"][0]
        rows = [{"step": i, "u": u, "v": v} for i, (u, v) in enumerate(field["centers"])]
        return (
            {"final center (6 decimals)": [round(x, 6) for x in field["centers"][-1]]},
            rows,
            field["dispatches"] * cells,
        )
    if key == "SUB03":
        return (
            {
                "incoming by vertex": {str(row["id"]): row["incoming"] for row in r["rows"]},
                "link visits": r["link_visits"],
            },
            r["rows"],
            sum(row["incoming"] for row in r["rows"]),
        )
    if key == "SUB04":
        h = r["hypergraph"][0]
        return {k: h[k] for k in ("candidates", "accepted")}, h["decisions"], h["candidates"]
    if key == "SUB05":
        frames = r["frames"]
        rows = [
            {"tick": f["tick"], "id": identity, "x": x, "y": y}
            for f in frames
            for identity, (x, y) in zip(r["ids"], f["positions"], strict=True)
        ]
        return (
            {"tick": frames[-1]["tick"], "frames": len(frames), "last pairs": frames[-2]["pairs"]},
            rows,
            sum(f["pairs"] for f in frames[:-1]),
        )
    if key == "SUB06":
        receipt = r["receipt"]
        rows = [
            {k: agent[k] for k in ("id", "population", "store")}
            for agent in r["checkpoint"]["state"]["agents"]
        ]
        return (
            {
                "transfers": [x["accepted"] for x in receipt["transfers"]],
                "births": len(receipt["births"]),
            },
            rows,
            len(receipt["transfers"]),
        )
    if key == "SUB07":
        decisions = r["receipt"]["decisions"]
        join = decisions["join"]
        rows = [{"transition": k, **v} for k, v in decisions.items()]
        return (
            {"join requests": join["requested"], "joins": join["accepted"]},
            rows,
            sum(v["accepted"] for v in decisions.values()),
        )
    if key == "SUB09":
        rows = [
            {"step": i, "unit": u["id"], "activity": a}
            for i, step in enumerate(r["activity"], 1)
            for u, a in zip(data["initial"]["units"], step, strict=True)
        ]
        return {"activity": r["activity"]}, rows, r["checkpoint"]["body"]["work"]
    if key == "SUB10":
        rows = [{"policy": k, **r[k]} for k in ("once", "unfold")]
        return (
            {
                "stop": r["stop_reason"],
                "unique nodes": r["unfold"]["unique_discovered"],
                "visits": r["unfold"]["visits"],
            },
            rows,
            r["unfold"]["visits"],
        )
    if key == "SUB11":
        positions = r["state"]["positions"]
        rows = [{"vertex": i, "x": x, "y": y} for i, (x, y) in enumerate(positions)]
        return (
            {
                "tick": r["state"]["tick"],
                "areas": r["geometry"]["areas"],
                "failure": r["failure"],
                "first vertex": positions[0],
            },
            rows,
            len(r["passes"]) * len(data["constraints"]),
        )
    if key == "SUB12":
        rows = [
            {"node": i, "symbol": node[0], "arguments": node[1:], "root": i == r["state"]["root"]}
            for i, node in enumerate(r["state"]["nodes"])
        ]
        return {k: r[k] for k in ("reason", "reductions", "work")}, rows, r["work"]
    raise ValueError("unknown observation")


def prepare_arm(binary, key, source, backend):
    tmp = source.parent
    plan = None
    if source.suffix == ".yaml":
        plan = json.loads(call(binary, tmp, "plan", source))
        data = plan["recipe"]
    else:
        data = json.loads(source.read_bytes())
    native = json.loads(call(binary, tmp, "recursive-plan", source)) if key == "SUB10" else plan
    budget = family_budget.forecast(key, data, native)
    if backend != "cpu":
        if plan:
            require(
                plan["placement"]["backend"] == backend
                and plan["placement"]["policy"] == "require",
                "unexpected native placement",
            )
            if key == "SUB04":
                n = len(data["model"]["initial"]["edges"])
                device = 4 * (12 * n + 2 * n * n)
            else:
                device = 2 * budget["buffers"]["current"] + (4 if key == "SUB01" else 0)
            budget["buffers"]["device"] = device
            budget["workspace_bytes"] += device
            return source, data, plan, budget
        initial = data.get("initial")
        if key == "SUB03":
            n, m = len(initial["vertices"]), len(initial["links"])
            device = 4 * (2 * n + 1 + 2 * m + 4 * n)
        elif key == "SUB12":
            from engines.symbolic.device import buffer_bytes, compile_patterns

            _, patterns = compile_patterns(data)
            limit = data["limits"]["nodes"]
            device = buffer_bytes(patterns, limit, limit)
            budget["buffers"]["match_cache"] = 8 * limit
            budget["workspace_bytes"] += 8 * limit
        elif key == "SUB11":
            from collections import Counter

            from engines.mesh.device import buffer_bytes

            groups = Counter(e["group"] for e in data["constraints"])
            device = buffer_bytes(len(data["vertices"]), max(groups.values()))
        elif key == "SUB10":
            scratch = 32 * min(16384, data["visit_cap"])
            device = native["peak_live_bytes"] + scratch
        elif key == "SUB09":
            n, m = len(initial["units"]), len(initial["edges"])
            device = 4 * (11 * n + 6 * m + 1) + budget["buffers"]["history"] // 2
        elif key == "SUB08":
            device = 4 * (10 + 256 * 3 + 64)
        elif key == "SUB07":
            from engines.chemistry.token_device import buffer_bytes

            device = buffer_bytes(data["model"])
        elif key == "SUB06":
            device = 64 * sum(len(a.get("requests", [])) for a in data["phase"]["actions"])
        else:
            n = len(initial["bodies"])
            m = min(initial["pair_cap"], n * (n - 1) // 2) + len(initial["bonds"])
            device = 4 * (8 * m + 5 * n + 1)
            budget["buffers"]["contacts_and_indices"] = 56 * m
            budget["workspace_bytes"] += 56 * m
        budget["buffers"]["packed_host"] = scratch if key == "SUB10" else device
        budget["buffers"]["device"] = device
        budget["workspace_bytes"] += device + budget["buffers"]["packed_host"]
        if key not in ("SUB10", "SUB11", "SUB12"):
            budget["native"] = {"backend": backend, "device_buffer_bytes": device}
    return source, data, plan, budget


def neural_error(actual, expected):
    """Bound roundoff in state values while requiring exact topology, times and counts."""
    if isinstance(expected, dict):
        require(actual.keys() == expected.keys(), "neural fields changed")
        return max((neural_error(actual[k], v) for k, v in expected.items()), default=0)
    if isinstance(expected, list):
        return max((neural_error(a, b) for a, b in zip(actual, expected, strict=True)), default=0)
    if isinstance(expected, float):
        return abs(actual - expected)
    require(actual == expected, "neural structure or counters changed")
    return 0


def observe(binary, key, arm, control, backend):
    source, data, plan, budget = arm
    tmp = source.parent
    unit, bound = estimate(key, data, len(plan["jobs"]) if plan else 1)
    raw = call(
        binary, tmp, *command(key, source, backend), code=int(key == "SUB10" and not control)
    )
    if plan:
        report = json.loads((tmp / "output/reports/summary.json").read_bytes())
        require(
            report["backend"] == backend
            and report["completed"] == report["planned"] == len(plan["jobs"])
            and not report["failed_attempts"]
            and report["study_sha256"] == plan["study_sha256"],
            f"{key} incomplete campaign",
        )
    else:
        report = json.loads(raw)
    if key == "SUB08":
        pause = report["status"]
        states = [report]
        if not control:
            (tmp / "parent.json").write_bytes(raw)
            report = json.loads(
                call(
                    binary,
                    tmp,
                    "substrate",
                    tmp / "vm-commit.json",
                    "parent.json",
                    *([] if backend == "cpu" else ["--backend", backend]),
                )
            )
            states.append(report)
        tape = report["child"]["checkpoint"]["body"]["tape"] if "child" in report else None
        endpoint = {"pause": pause, "child tape": tape}
        rows = [
            {
                "status": s["status"],
                **{k: s["checkpoint"]["body"][k] for k in ("pc", "used", "draft", "tape")},
            }
            for s in states
        ]
        used = rows[-1]["used"]
    else:
        endpoint, rows, used = measure(key, report, data)
    require(0 <= used <= bound, f"{key} exceeded {unit} bound")
    cost = {"unit": unit, "bound": bound, "observed": used}
    if plan:
        cost["projected_bytes"] = plan["storage"]["projected_bytes"]
    resources = family_budget.verify(budget, endpoint, rows, report)
    view = {"work": cost, "rows": rows, "resources": resources}
    if backend != "cpu" and plan:
        from .family_native import compare

        cpu_path = tmp / "cpu.yaml"
        cpu_path.write_text(encode({**data, "execution": {**data["execution"], "backend": "cpu"}}))
        call(binary, tmp, "run", cpu_path, "cpu")
        view.update(compare(binary, tmp, NATIVE[key], plan, report, budget["buffers"]["device"]))
    elif backend != "cpu" and key == "SUB12":
        placement = report.pop("placement")
        cpu = json.loads(call(binary, tmp, "project", "symbolic", source))
        require(
            placement["backend"] == backend
            and placement["operation"] == "symbolic.match.v1"
            and 0 < placement["device_buffer_bytes"] <= budget["buffers"]["device"]
            and 0
            < placement["dispatches"]
            <= placement["matched_nodes"]
            <= len(report["state"]["nodes"])
            and report == cpu,
            "Symbolic device result differs from CPU or forecast",
        )
        view.update(placement=placement)
    elif backend != "cpu" and key == "SUB11":
        placement = report.pop("placement")
        cpu = json.loads(call(binary, tmp, "project", "mesh", source))
        require(
            placement["backend"] == backend
            and placement["operation"] == "mesh.jacobi32.v1"
            and placement["device_buffer_bytes"] == budget["buffers"]["device"]
            and placement["dispatches"] == 2 * len(report["passes"])
            and report == cpu,
            "Mesh device control differs from CPU or forecast",
        )
        view.update(placement=placement)
    elif backend != "cpu" and key == "SUB10":
        cpu = json.loads(call(binary, tmp, "recursive", source, "reference", code=int(not control)))
        placement = report.pop("placement")
        require(
            report["backend"] == placement["backend"] == backend
            and placement["operation"] == "recursive.frontier.v1"
            and placement["growth_dispatches"] == report["generation"]
            and placement["gather_dispatches"] >= 2
            and placement["dispatches"]
            == placement["growth_dispatches"] + placement["gather_dispatches"]
            and placement["device_buffer_bytes"] == budget["buffers"]["device"]
            and report == {**cpu, "backend": backend}
            and (tmp / "output/state.bin").read_bytes()
            == (tmp / "reference/state.bin").read_bytes(),
            "recursive device result differs from CPU or forecast",
        )
        view.update(placement=placement)
    elif backend != "cpu" and key == "SUB09":
        placement = report.pop("placement")
        cpu = json.loads(call(binary, tmp, "substrate", source))
        for run_result in (report, cpu):
            run_result["checkpoint"].pop("sha256")
        require(
            report["checkpoint"]["body"].pop("profile") == f"neural.sparse32.{backend}.v1"
            and placement["backend"] == backend
            and placement["operation"] == "neural.sparse32.v1"
            and placement["dispatches"]
            == sum(
                1 + int("modulation" in step and bool(data["initial"]["edges"]))
                for step in data["steps"]
            )
            and placement["device_buffer_bytes"] == budget["buffers"]["device"]
            and 2 * placement["delay_bytes"] == budget["buffers"]["history"],
            "unexpected neural placement",
        )
        error = neural_error(report, cpu)
        require(error <= 1e-5, "neural state tolerance exceeded")
        view.update(placement=placement, max_state_error=error)
    elif backend != "cpu" and key == "SUB08":
        placements = []
        for i, state in enumerate(states):
            args = [tmp / "vm-commit.json", "parent.json"] if i else [source]
            cpu = json.loads(call(binary, tmp, "substrate", *args))
            placement = state.pop("placement")
            require(
                state == cpu
                and placement["backend"] == backend
                and placement["operation"] == "vm.execute.v1"
                and placement["device_buffer_bytes"] == budget["buffers"]["device"]
                and placement["instances"] == placement["dispatches"] == 1
                and (not placements or placement == placements[0]),
                "VM device result differs from CPU or placement changed",
            )
            placements.append(placement)
        view.update(placement={**placements[0], "dispatches": len(placements)})
    elif backend != "cpu" and key in ("SUB06", "SUB07"):
        cpu = json.loads(call(binary, tmp, "project", source.stem, source))
        placement = report.pop("placement")
        require(
            report == cpu
            and placement["backend"] == backend
            and placement["device_buffer_bytes"] <= budget["buffers"]["device"],
            "family device result differs from CPU",
        )
        view.update(placement=placement)
    elif backend != "cpu" and key == "SUB05":
        placement = report["placement"]
        require(
            placement["backend"] == backend
            and placement["operation"] == "particle.force32.v1"
            and 0 < placement["device_buffer_bytes"] <= budget["buffers"]["device"]
            and data["steps"] <= placement["dispatches"] <= 2 * data["steps"],
            "unexpected particle placement",
        )
        cpu = json.loads(call(binary, tmp, "substrate", source))
        require(report["ids"] == cpu["ids"], "particle IDs changed")
        errors = []
        for gpu, ref in zip(report["frames"], cpu["frames"], strict=True):
            require(
                all(gpu.get(k) == ref.get(k) for k in ("tick", "pairs", "coincident")),
                "particle topology changed",
            )
            for a, b in zip(gpu["positions"], ref["positions"], strict=True):
                errors.extend(abs(x - y) for x, y in zip(a, b, strict=True))
        require(max(errors) <= 1e-5, "particle position tolerance exceeded")
        view.update(placement=placement, max_position_error=max(errors))
    elif backend != "cpu":
        placement = report["placement"]
        require(
            placement["backend"] == backend
            and placement["device_buffer_bytes"] == budget["buffers"]["device"]
            and placement["dispatches"] == 1,
            "unexpected graph placement",
        )
        cpu = json.loads(call(binary, tmp, "substrate", source))
        require(
            all(report[k] == cpu[k] for k in ("rows", "ordered_id_sums", "link_visits")),
            "graph device result differs from CPU",
        )
        view.update(placement=placement, ordered_id_sums=report["ordered_id_sums"])
    return endpoint, view


def prepare(binary, card, tmp, backend):
    tmp.mkdir()
    key = card["id"]
    for name, digest in card["inputs"].items():
        data = (BUNDLE / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"{key} changed input {name}")
        if key in NATIVE and backend != "cpu":
            token = b"  backend: cpu\n"
            require(data.count(token) == 1, "expected one native CPU selection")
            data = data.replace(token, f"  backend: {backend}\n".encode())
        (tmp / name).write_bytes(data)
    source = tmp / next(iter(card["inputs"]))
    reference = prepare_arm(binary, key, source, backend)
    null, bad = variants(key, reference[1])
    paths = []
    for label, variant in (("null", null), ("invalid", bad)):
        folder = tmp / label
        folder.mkdir()
        path = folder / source.name
        path.write_text(encode(variant))
        paths.append(path)
    return card, reference, prepare_arm(binary, key, paths[0], backend), paths[1]


def check(binary, backend, card, reference, control, bad):
    key = card["id"]
    observed, view = observe(binary, key, reference, False, backend)
    require(observed == card["expected"], f"{key} expected {card['expected']}, observed {observed}")
    result, null_view = observe(binary, key, control, True, backend)
    require(result == card["null_expected"], f"{key} unexpected null {result}")
    diagnostic = call(
        binary, bad.parent, *command(key, bad, backend), code=2, rejection=CONTROLS[key][2]
    )
    return {
        **card,
        "backend": backend,
        "observed": observed,
        "view": view,
        "null": result,
        "null_view": null_view,
        "diagnostic": diagnostic,
        "null_sha256": hashlib.sha256(control[0].read_bytes()).hexdigest(),
        "invalid_sha256": hashlib.sha256(bad.read_bytes()).hexdigest(),
    }


def run(binary, selection, *, backend="cpu", plan_only=False, workspace=None, trace=None):
    require(selection == "all" or selection in CASES, "unknown family")
    if backend != "cpu":
        require(backend in ("metal", "cuda", "rocm"), "unknown device backend")
        for key in CASES if selection == "all" else [selection]:
            provider = PROVIDERS[key]
            require(
                (binary / f"biosphere-{provider}-{backend}").is_file(),
                f"unavailable {provider} backend: {backend}",
            )
    binary = binary.resolve()
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        prepared = [
            prepare(binary, card, root / card["id"], backend)
            for card in inventory()
            if selection in ("all", card["id"])
        ]
        cases = [
            {"id": card["id"], "reference": ref[3], "null": null[3]}
            for card, ref, null, _ in prepared
        ]
        receipt = family_budget.admission(cases, workspace, trace)
        if plan_only:
            return receipt
        return [check(binary, backend, *case) for case in prepared]
