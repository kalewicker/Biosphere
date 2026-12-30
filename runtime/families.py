"""LIB05. Run the same bounded CPU examples from Studio and the CLI."""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .family_controls import CONTROLS, estimate, variants
from .plan import ROOT, encode, require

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


def command(key, source):
    if key in ("SUB01", "SUB02", "SUB04"):
        return "run", source, "output"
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


def observe(binary, tmp, key, source, data, control):
    plan = None
    if source.suffix == ".yaml":
        plan = json.loads(call(binary, tmp, "plan", source))
        data = plan["recipe"]
    unit, bound = estimate(key, data, len(plan["jobs"]) if plan else 1)
    raw = call(binary, tmp, *command(key, source), code=int(key == "SUB10" and not control))
    if plan:
        report = json.loads((tmp / "output/reports/summary.json").read_bytes())
        require(
            report["backend"] == "cpu"
            and report["completed"] == report["planned"] == len(plan["jobs"])
            and not report["failed_attempts"]
            and report["study_sha256"] == plan["study_sha256"],
            f"{key} incomplete CPU campaign",
        )
    else:
        report = json.loads(raw)
    if key == "SUB08":
        pause = report["status"]
        states = [report]
        if not control:
            (tmp / "parent.json").write_bytes(raw)
            report = json.loads(
                call(binary, tmp, "substrate", tmp / "vm-commit.json", "parent.json")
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
    return endpoint, {"work": cost, "rows": rows}, data


def check(binary, card, tmp):
    key = card["id"]
    for name, digest in card["inputs"].items():
        data = (BUNDLE / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"{key} changed input {name}")
        (tmp / name).write_bytes(data)
    source = tmp / next(iter(card["inputs"]))
    data = None if source.suffix == ".yaml" else json.loads(source.read_bytes())
    observed, reference, data = observe(binary, tmp, key, source, data, False)
    require(observed == card["expected"], f"{key} expected {card['expected']}, observed {observed}")
    null, bad = variants(key, data)
    validation = {}
    for label, variant in (("null", null), ("invalid", bad)):
        folder = tmp / label
        folder.mkdir()
        path = folder / source.name
        path.write_text(encode(variant))
        validation[label + "_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        if label == "null":
            result, view, _ = observe(binary, folder, key, path, variant, True)
            require(result == card["null_expected"], f"{key} unexpected null {result}")
            validation.update(null=result, null_view=view)
        else:
            validation["diagnostic"] = call(
                binary, folder, *command(key, path), code=2, rejection=CONTROLS[key][2]
            )
    return {**card, "backend": "cpu", "observed": observed, "view": reference, **validation}


def run(binary, selection):
    require(selection == "all" or selection in CASES, "unknown family")
    results = []
    for card in inventory():
        if selection in ("all", card["id"]):
            with TemporaryDirectory() as folder:
                results.append(check(binary.resolve(), card, Path(folder).resolve()))
    return results
