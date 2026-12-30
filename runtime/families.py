"""LIB05. Run the same bounded CPU examples from Studio and the CLI."""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .plan import ROOT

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
    "SUB11": ("Mesh", ("mesh.json",), {"tick": 4, "areas": [1.0], "failure": None}),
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
        }
        for key, (title, names, expected) in CASES.items()
    ]


def observe(binary, key, sources, tmp):
    def call(*args, code=0):
        p = subprocess.run(
            [binary / "biosphere", *args], cwd=tmp, capture_output=True, timeout=30, check=False
        )
        if p.returncode != code:
            raise ValueError(
                f"{key} exit {p.returncode} {p.stderr.decode(errors='replace')[-512:]}"
            )
        return p.stdout

    source = sources[0]
    if key in ("SUB01", "SUB02", "SUB04"):
        call("run", source, "output")
        report = json.loads((tmp / "output/reports/summary.json").read_bytes())
        if (
            report["backend"] != "cpu"
            or report["completed"] != report["planned"]
            or report["failed_attempts"]
        ):
            raise ValueError(f"{key} incomplete CPU campaign")
        if key == "SUB01":
            return {
                "ticks": report["life"][0]["dispatches"],
                "final populations": sorted(row["counts"][-1] for row in report["life"]),
            }
        if key == "SUB02":
            return {
                "final center (6 decimals)": [
                    round(x, 6) for x in report["field"][0]["centers"][-1]
                ]
            }
        return {k: report["hypergraph"][0][k] for k in ("candidates", "accepted")}
    if key == "SUB10":
        r = json.loads(call("recursive", source, "output", code=1))
        return {
            "stop": r["stop_reason"],
            "unique nodes": r["unfold"]["unique_discovered"],
            "visits": r["unfold"]["visits"],
        }
    if key in ("SUB06", "SUB07", "SUB11", "SUB12"):
        r = json.loads(call("project", source.stem, source))
        if key == "SUB06":
            return {
                "transfers": [x["accepted"] for x in r["receipt"]["transfers"]],
                "births": len(r["receipt"]["births"]),
            }
        if key == "SUB07":
            join = r["receipt"]["decisions"]["join"]
            return {"join requests": join["requested"], "joins": join["accepted"]}
        if key == "SUB11":
            return {
                "tick": r["state"]["tick"],
                "areas": r["geometry"]["areas"],
                "failure": r["failure"],
            }
        return {k: r[k] for k in ("reason", "reductions", "work")}
    raw = call("substrate", source)
    r = json.loads(raw)
    if key == "SUB03":
        return {
            "incoming by vertex": {str(row["id"]): row["incoming"] for row in r["rows"]},
            "link visits": r["link_visits"],
        }
    if key == "SUB05":
        frames = r["frames"]
        return {
            "tick": frames[-1]["tick"],
            "frames": len(frames),
            "last pairs": frames[-2]["pairs"],
        }
    if key == "SUB08":
        (tmp / "parent.json").write_bytes(raw)
        child = json.loads(call("substrate", sources[1], "parent.json"))["child"]
        return {"pause": r["status"], "child tape": child["checkpoint"]["body"]["tape"]}
    return {"activity": r["activity"]}


def run(binary, selection):
    if selection != "all" and selection not in CASES:
        raise ValueError("unknown family")
    results = []
    for card in inventory():
        key = card["id"]
        if selection not in ("all", key):
            continue
        with TemporaryDirectory() as folder:
            tmp = Path(folder).resolve()
            sources = []
            for name, digest in card["inputs"].items():
                data = (BUNDLE / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"{key} changed input {name}")
                path = tmp / name
                path.write_bytes(data)
                sources.append(path)
            observed = observe(binary.resolve(), key, sources, tmp)
            if observed != card["expected"]:
                raise ValueError(f"{key} expected {card['expected']}, observed {observed}")
            results.append({**card, "backend": "cpu", "observed": observed})
    return results
