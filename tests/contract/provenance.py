"""Installed CPU replay, event identity and matched counterfactual dependencies."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def call(*args, code=0):
    result = subprocess.run([cli, *args], capture_output=True, check=False, text=True, timeout=60)
    assert result.returncode == code, (args, result.stderr, result.stdout[-300:])
    if code == 0 and args[0] == "project":
        return json.loads(result.stdout)
    return result.stderr


def trace(source, name, *opts):
    dest = tmp / name
    result = call("project", "trace", tmp / source, *opts, "--export", dest)
    data = json.loads(dest.read_text())
    assert data["sha256"] == result["sha256"] and result["events"] == len(data["events"])
    assert all(s["verified_files"] >= 3 for s in data["sources"])
    return data["events"]


def compare(left, right, code=0):
    return call("project", "correspond", tmp / left, tmp / right, code=code)


with TemporaryDirectory() as work:
    tmp = Path(work)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = tmp / "bin/biosphere"
    examples = tmp / "share/biosphere/examples"
    for name in ("life", "gray-scott", "hypergraph", "growth"):
        call("run", examples / (name + ".yaml"), tmp / name, code=int(name == "growth"))
    call("fork", tmp / "life", examples / "life-fork.json", tmp / "fork")
    parent = trace("life", "parent", "--run", "torus")
    assert len(parent) == 49 * 99
    assert parent[99]["reads"] == [[i, 0] for i in (98, 88, 89, 10, 1, 21, 11, 12, 0)]
    wall = trace("life", "wall", "--run", "wall")
    assert wall[99]["reads"].count(None) == 5
    assert "incompatible origins" in compare("parent", "wall", code=2)
    births = {}
    for i, event in enumerate(parent):
        w = event["writes"][0]
        if w.get("created"):
            births.setdefault(w["site"], set()).add(w["entity"])
        elif w["value"]:
            assert w["entity"] == parent[i - 99]["writes"][0]["entity"]
        if event["destroyed"]:
            assert not w["value"] and event["destroyed"] == [parent[i - 99]["writes"][0]["entity"]]
    assert any(len(ids) > 1 for ids in births.values())
    branches = {
        arm: trace("fork", arm, "--run", arm, "--parent", tmp / "life")
        for arm in ("control", "sham", "intervention")
    }
    assert branches["control"] == parent
    edit = 13 * 99
    assert branches["sham"][:edit] == branches["intervention"][:edit] == parent[:edit]
    sham = compare("control", "sham")
    assert sham["identical"] == len(parent) and not sham["changed"] and sham["right_only"] == [edit]
    assert sham["identical_ranges"] == [
        {"left": 0, "right": 0, "length": edit},
        {"left": edit, "right": edit + 1, "length": len(parent) - edit},
    ]
    assert not sham["births"]["right_only"] and not sham["births"]["left_only"]
    real = compare("sham", "intervention")
    assert real["births"]["left_only"] and real["births"]["right_only"]
    assert len(real["changed"]) == 3333
    assert sum(d["value_changed"] for d in real["changed"]) == 349
    assert sum(not d["value_changed"] and d["identity_changed"] for d in real["changed"]) == 10
    for arm in ("sham", "intervention"):
        events = branches[arm]
        assert events[edit]["key"] == [12, "set_cell", 37]
        result = call("project", "slice", tmp / arm, events[edit]["id"], "--direction", "forward")
        assert result["window"] == [12, 48] and result["instrumentation"] == "cell"
        assert (
            result["external_reads"] > 0
            and result["dropped_edges"] == result["unresolved_inputs"] == 0
        )
        forward = result["indices"]
        assert forward[:10] == [edit] + [edit + 1 + i for i in (25, 26, 27, 36, 37, 38, 47, 48, 49)]
        back = call("project", "slice", tmp / arm, str(edit + 1 + 37))["indices"]
        assert edit in back and 12 * 99 + 37 in back and edit + 1 not in back
        if arm == "intervention":
            assert {d["right"] for d in real["changed"]} == set(forward)
    assert "--parent" in call(
        "project", "trace", tmp / "fork", "--run", "sham", "--export", tmp / "bad", code=2
    )
    assert not (tmp / "bad").exists()
    assert "already exists" in call(
        "project", "trace", tmp / "gray-scott", "--export", tmp / "parent", code=2
    )
    assert "unknown event" in call("project", "slice", tmp / "parent", "missing", code=2)
    big = (examples / "life.yaml").read_text().replace("width: 11", "width: 121")
    (tmp / "big.yaml").write_text(big)
    call("run", tmp / "big.yaml", tmp / "big")
    assert "exceeds budget" in call(
        "project", "trace", tmp / "big", "--run", "torus", "--export", tmp / "bad", code=2
    )
    assert not (tmp / "bad").exists()
    field = trace("gray-scott", "field")
    assert len(field) == 63 * 17 and field[63]["reads"] == [[i, 0] for i in (0, 8, 1, 54, 9)]
    assert field[31]["writes"][0]["value"] == [0x3F000000, 0x3E800000]
    call("restore", tmp / "gray-scott", "4", tmp / "restored")
    assert trace("restored", "continued", "--parent", tmp / "gray-scott") == field
    # A failed candidate still reads two edges. Quiescence commits no writes.
    quiet = (
        (examples / "hypergraph.yaml")
        .read_text()
        .replace("[0, 1, 2]", "[0, 8, 2]")
        .replace("[7, 8, 9]", "[7, 12, 9]")
    )
    (tmp / "quiet.yaml").write_text(quiet)
    call("run", tmp / "quiet.yaml", tmp / "quiet")
    final = trace("quiet", "idle")[-1]
    assert final["key"] == [1, "quiescence", 0] and not final["writes"]
    assert final["decisions"] == [["miss", 10, 20], ["miss", 10, 30], ["miss", 40, 50]]
    edges = trace("hypergraph", "swap")
    assert edges[-1]["decisions"] == [
        ["accept", 10, 20],
        ["blocked_left", 10, 30],
        ["accept", 40, 50],
    ]
    assert [e["writes"][0]["entity"] for e in edges[:-1]] == [
        w["entity"] for w in edges[-1]["writes"]
    ]
    growth = trace("growth", "capped")
    assert len(growth) == 16
    call("restore", tmp / "growth", "4", tmp / "child", "--edge-cap", "40")
    child = trace("child", "extended", "--parent", tmp / "growth")
    assert child[:16] == growth and len(child) == 32
    for event in child[1:]:
        assert event["destroyed"] == [event["key"][2]]
        assert len({w["entity"] for w in event["writes"] if w["created"]}) == 2
    # Renumber the seed and every allocator output, leaving all logical births unchanged.
    recipe = (
        (examples / "growth.yaml")
        .read_text()
        .replace("id: 1,", "id: 101,")
        .replace("edge_cap: 20", "edge_cap: 40")
    )
    (tmp / "offset.yaml").write_text(recipe)
    call("run", tmp / "offset.yaml", tmp / "offset")
    offset = trace("offset", "shifted")
    assert child[1]["writes"][0]["site"] != offset[1]["writes"][0]["site"]
    match = compare("extended", "shifted")
    assert match["identical"] == 32 and match["births"]["shared"] == 63
    corrupt = json.loads((tmp / "field").read_text())
    corrupt["events"][0]["writes"][0]["value"] = [0, 0]
    (tmp / "bad").write_text(json.dumps(corrupt))
    assert "digest" in compare("field", "bad", code=2)
    frame = next((tmp / "gray-scott").glob("runs/*/attempts/1/output/1.field"))
    frame.write_bytes(b"damaged")
    assert "replay mismatch" in call(
        "project", "trace", tmp / "gray-scott", "--export", tmp / "refused", code=2
    )
    assert not (tmp / "refused").exists()
