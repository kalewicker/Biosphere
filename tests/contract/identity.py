"""Installed MET10 identity, alternatives, incarnation turnover and out-of-sample tests."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def invoke(*args, fail=False):
    result = subprocess.run(
        [cli, "project", "identity", *args], capture_output=True, timeout=30, check=False
    )
    if fail:
        assert result.returncode == 2 and not result.stdout
    else:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)


with TemporaryDirectory() as folder:
    tmp = Path(folder)
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", tmp],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    sys.path.insert(0, str(tmp / "share/biosphere/project-runtime"))
    from science.specimens import identity

    cli = tmp / "bin/biosphere"
    report = invoke()
    path = tmp / "record.json"
    path.write_text(json.dumps(report))
    assert invoke("--verify", path) == {"verified": True}
    assert report["policy"]["capture"] == 13
    for name, scene in report["scenes"].items():
        assert len(scene["frames_sha256"]) == 25
        occupancy = [dict(row) for row in scene["occupancy"]]
        for t, frame in enumerate(occupancy):
            for site, born in frame.items():
                assert born == (occupancy[t - 1].get(site, t) if t else 0)
        for detector, claim in scene["claims"].items():
            frames = claim["frames"]
            assert len(frames) == 25
            for t, nodes in enumerate(frames):
                if detector == "process" and t < 7:
                    assert not nodes
                    continue
                assert sorted(i for n in nodes for i in n["sites"]) == sorted(occupancy[t])
                for n in nodes:
                    if detector == "process":
                        assert n["kind"] == ("motif/4/1/1" if name == "twins" else "motif/2/0/0")
                    for link in n["children"]:
                        (child,) = [m for m in frames[t + 1] if m["id"] == link["id"]]
                        assert dict(link, id=n["id"]) in child["parents"]
                        a, b = set(n["sites"]), set(child["sites"])
                        c = link["cost"]
                        x, y = c["delta"]
                        moved = {((i // 16 + y) % 16) * 16 + (i + x) % 16 for i in a}
                        assert c["total"] == len(a ^ b) + abs(x) + abs(y) + 2 * len(moved ^ b)
            comparisons = claim["comparisons"]
            assert len(comparisons) == len(frames[13])
            assert sorted(i for row in comparisons for i in row["control"]) == sorted(occupancy[13])
            for row in comparisons:
                assert len(row["control"]) == len(row["sites"]) and row["control"] != row["sites"]
                assert [h["time"] for h in row["held_out"]] == list(range(14, 25))
                assert row["exact"] == (
                    [0, 0] if name == "beacons" and detector == "component" else [11, 0]
                )
                if name == "twins":
                    assert row["complete_replacement"] == 17
                    assert [len(h["surviving_sites"]) for h in row["held_out"]] == [3, 2, 1] + [
                        0
                    ] * 8
                    assert all(len(h["descendants"]) == 1 for h in row["held_out"])
                else:
                    assert row["complete_replacement"] is None
    claims = report["scenes"]["beacons"]["claims"]
    components = claims["component"]["frames"]
    for t in range(0, 24, 2):
        for parent in components[t]:
            assert parent["outgoing"] == "split"
            links = parent["children"]
            assert len(links) == 2 and all(l["reciprocal_best"] for l in links)
            assert links[0]["cost"]["total"] == links[1]["cost"]["total"]
            siblings = {l["id"] for l in links}
            (joined,) = [
                n for n in components[t + 2] if {p["id"] for p in n["parents"]} == siblings
            ]
            assert joined["incoming"] == "merge"
    assert all(len(nodes) == 2 for nodes in claims["process"]["frames"][7:])
    # Disjoint tied competitors across a torus seam, followed by a gap.
    tied = identity.history("tie", [[("k", [0])], [("k", [15]), ("k", [1])], [], [("k", [0])]])
    assert [l["cost"]["total"] for l in tied[0][0]["children"]] == [3, 3]
    assert tied[-1][0]["incoming"] == "gap"
    uneven = identity.history("split", [[("k", [0, 1, 2, 3])], [("k", [0, 1]), ("k", [3])]])
    assert len(uneven[0][0]["children"]) == 2
    assert list(identity.incarnations([{0}, set(), {0}]))[-1] == {0: 2}
    assert not list(identity.motifs([[]] + [[frozenset({0})]] * 7))
    components[12][0]["children"].pop()
    path.write_text(json.dumps(report))
    invoke("--verify", path, fail=True)
