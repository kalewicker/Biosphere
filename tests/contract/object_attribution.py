"""Installed E10 object selection, continuity, recurrence and matched perturbations."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    p = subprocess.run([cli, *args], capture_output=True, text=True, check=False, timeout=60)
    assert p.returncode == code, (args, p.stderr, p.stdout[:200])
    if code:
        return p.stderr
    if args[0] == "project":
        return json.loads(p.stdout)


def fixture(name, cells=None):
    recipe = examples / "life.yaml"
    if cells:
        text = recipe.read_text().replace(
            "[[1, 0], [2, 1], [0, 2], [1, 2], [2, 2]]", json.dumps(cells)
        )
        recipe = root / (name + ".yaml")
        recipe.write_text(text)
    call("run", recipe, root / name)
    path = root / (name + ".json")
    call("project", "trace", root / name, "--run", "torus", "--export", path)
    return path


def assay(path, tick, site, kind, *args, start=0, code=0):
    return call(
        "project",
        "attribute",
        path,
        str(99 * tick + site),
        "--at",
        str(start),
        "--object",
        kind,
        *args,
        code=code,
    )


with TemporaryDirectory() as temp:
    root = Path(temp)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", root],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = root / "bin/biosphere"
    examples = root / "share/biosphere/examples"
    life = fixture("glider")
    original = life.read_bytes()

    def glider(*args, kind="glider", code=0):
        return assay(life, 24, 73, kind, *args, start=12, code=code)

    plan = glider("--live-only", "--pairs", "--preview")
    assert plan["plan"]["arms"] == 31 and "results" not in plan
    out = root / "result.json"
    glider("--live-only", "--pairs", "--expect-plan", plan["plan_sha256"], "--export", out)
    report = json.loads(out.read_text())
    assert report["counts"]["changed"] == 15 and all(r["sham_matched"] for r in report["results"])
    assert report["minimal_flips"] == [[37], [49], [58], [59], [60]]
    assert report["control_series"] == [1] * 13
    target = report["plan"]["target"]
    assert target["reference"][-1]["sites"] == [73, 85, 94, 95, 96]
    assert (
        target["object_id"]
        == assay(life, 24, 96, "glider", "--preview", start=12)["plan"]["target"]["object_id"]
    )
    assert "digest mismatch" in glider(
        "--live-only", "--pairs", "--expect-plan", plan["plan_sha256"], kind="component", code=2
    )
    components = glider("--live-only", kind="component")
    assert components["minimal_flips"] == [[49], [59], [60]]
    assert components["results"][1]["first_break"] == {"tick": 12, "reason": "split"}
    assert components["results"][4]["first_break"] == {"tick": 15, "reason": "gap"}
    assert components["results"][0]["value"] == 1 and not components["results"][0]["exact_endpoint"]
    assert glider("--endpoint", "structure", "--sites", "37", kind="component")[
        "minimal_flips"
    ] == [[37]]

    # A gap in template isolation cannot be repaired retrospectively by an exact match.
    opts = ("--sites", "34", "45", "--pairs")
    interrupted = glider(*opts)
    pair = interrupted["results"][-1]
    assert pair["first_break"] == {"tick": 13, "reason": "gap"}
    assert pair["grid_hamming"] == [2, 1, 2] + [0] * 10
    assert pair["footprint_mismatch_ticks"] == [13, 14] and pair["exact_endpoint"]
    assert pair["value"] == 0 and not pair["linked_endpoint"] and pair["tracked_endpoint"] is None
    assert interrupted["minimal_flips"] == [[34, 45]] and pair["interaction"] == -1
    presence = glider(*opts, "--endpoint", "presence")
    assert presence["results"][-1]["value"] == 1 and presence["control_series"] == [1]
    assert life.read_bytes() == original

    # This five-cell precursor first matches phase 3 after the first update.
    seed = fixture("precursor", [[0, 0], [2, 0], [2, 1], [1, 2], [2, 2]])
    assert "control track interrupted by gap" in assay(seed, 1, 1, "glider", "--preview", code=2)
    formation = assay(seed, 1, 1, "glider", "--endpoint", "presence", "--live-only")
    assert formation["plan"]["target"]["reference"] == [
        {"kind": "glider/3", "sites": [1, 13, 14, 23, 24]}
    ]
    assert formation["minimal_flips"] == [[0], [2], [13], [23], [24]]

    # A second block is not a substitute for the selected one. Bridging them is a merge.
    blocks = fixture("blocks", [[x, y] for x in (2, 3, 5, 6) for y in (2, 3)])
    bridge = assay(blocks, 2, 24, "component", "--sites", "26")["results"][0]
    assert bridge["first_break"] == {"tick": 0, "reason": "merge"}
    repair = assay(blocks, 2, 24, "component", "--sites", "24", "--endpoint", "structure")[
        "results"
    ][0]
    assert repair["status"] == "recovered" and repair["different_ticks"] == [0]
    assert repair["linked_endpoint"] and repair["first_break"] is None
    dead = assay(blocks, 2, 24, "component", "--sites", "24", "25", "--pairs")["results"][-1]
    assert not dead["exact_endpoint"] and dead["first_break"] == {"tick": 1, "reason": "gap"}

    beacon = fixture("beacon", [[x, y] for a in (1, 3) for x in (a, a + 1) for y in (a, a + 1)])
    assert "control track interrupted" in assay(beacon, 2, 12, "component", "--preview", code=2)
    assert (
        assay(beacon, 2, 12, "component", "--endpoint", "presence", "--preview")["plan"]["target"][
            "value"
        ]
        == 1
    )
    cycle = assay(beacon, 2, 12, "beacon", "--sites", "12")
    assert [r["kind"] for r in cycle["plan"]["target"]["reference"]] == [
        "beacon/0",
        "beacon/1",
        "beacon/0",
    ]

    members = assay(blocks, 2, 24, "component", "--members-only", "--preview")["plan"]["candidates"]
    assert [c["site"] for c in members] == [24, 25, 35, 36] and all(
        c["member_at_edit"] for c in members
    )
    assert repair["link_iou"] == [0.75, 0.75, 1]
    assert "tracked object" in glider("--members-only", "--endpoint", "presence", code=2)

    # A wrapped neighbor of the specimen is outside the selected cell's own reads.
    assert "distinct producers" in call(
        "project", "attribute", life, "2449", "--at", "23", "--sites", "5", code=2
    )
    context = assay(life, 24, 73, "glider", "--endpoint", "presence", "--sites", "5", start=23)
    assert context["minimal_flips"] == [[5]]
    assert context["plan"]["target"]["slice_roots"] > 5

    wall = root / "wall.json"
    call("project", "trace", root / "glider", "--run", "wall", "--export", wall)
    assert "periodic" in assay(wall, 1, 11, "component", "--preview", code=2)
    assert "live cell" in assay(life, 1, 0, "component", code=2)
    assert "exactly one detection" in glider("--preview", kind="beacon", code=2)
    assert "requires --object" in call(
        "project", "attribute", life, "2449", "--at", "12", "--endpoint", "presence", code=2
    )
