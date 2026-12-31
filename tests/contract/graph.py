"""SUB03 / SUB16. Independent directed multigraph oracle and physical placement evidence."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
device = backend != "cpu"
flags = ["--backend", backend] if device else []
maximum = 2**32 - 1


def sha(data):
    return hashlib.sha256(data).hexdigest()


def call(*args, reject=False):
    p = subprocess.run([cli, *args], capture_output=True, check=False, timeout=30)
    assert p.returncode == (2 if reject else 0), (args, p.stderr[-500:])
    if reject:
        assert not p.stdout
        return p.stderr.decode()
    return json.loads(p.stdout)


def oracle(vertices, links):
    incoming = {k: [] for k in vertices}
    outgoing = {k: [] for k in vertices}
    for edge, a, b in links:
        incoming[b].append((a, edge))
        outgoing[a].append((b, edge))

    def moment(items):
        return sum(i * edge for i, (_, edge) in enumerate(sorted(items), 1)) & maximum

    return [
        {"id": k, "incoming": len(incoming[k]), "outgoing": len(outgoing[k])}
        for k in sorted(vertices)
    ], [
        {"id": k, "incoming": moment(incoming[k]), "outgoing": moment(outgoing[k])}
        for k in sorted(vertices)
    ]


def check(label, vertices, links):
    path.write_text(
        json.dumps({"kind": "graph", "initial": {"vertices": vertices, "links": links}})
    )
    rows, sums = oracle(vertices, links)
    expected = {"rows": rows, "ordered_id_sums": sums, "kind": "graph", "link_visits": len(links)}
    result = call("substrate", path, *flags)
    place = result.pop("placement")
    assert result == expected, label
    assert place["backend"] == backend
    if device:
        cpu = call("substrate", path)
        assert cpu.pop("placement") == {"backend": "cpu"} and cpu == result
        assert place["device"] and place["runtime"] and place["group_width"] > 0
        assert place["operation"] == "graph.ordered_degrees.v1" and place["dispatches"] == 1
        n, m = len(vertices), len(links)
        assert place["segments"] == 2 * n
        assert place["input_bytes"] == 4 * (2 * n + 1 + 2 * m)
        assert place["output_bytes"] == 16 * n
        assert place["device_buffer_bytes"] == 24 * n + 8 * m + 4
    cases.append(
        {
            "case": label,
            "vertices": len(vertices),
            "links": len(links),
            "placement": place,
            "input_sha256": sha(path.read_bytes()),
            "result_sha256": sha(json.dumps(result, sort_keys=True).encode()),
        }
    )
    return rows


cases = []
with TemporaryDirectory() as tmp:
    path = Path(tmp) / "request.json"
    ids = [8, 9, 10]
    links = [[2, 8, 9], [1, 8, 9], [3, 9, 9], [4, 9, 10]]
    base = check("example", ids, links)
    assert base[1] == {"id": 9, "incoming": 3, "outgoing": 2}
    assert check("permuted", ids[::-1], links[::-1]) == base
    rename = {8: maximum, 9: 0, 10: 61}
    mapped = check(
        "relabeled", list(rename.values()), [[i, rename[a], rename[b]] for i, a, b in links]
    )
    assert sorted([dict(r, id=rename[r["id"]]) for r in base], key=lambda r: r["id"]) == mapped
    check("null", ids, [])
    check("tail", list(range(67)), [[maximum - i, i % 67, (i * 13) % 67] for i in range(513)])
    check("long segment", list(range(4096)), [[maximum - i, i % 4096, 2] for i in range(65536)])
    for bad, reason in (
        (links + [[5, 9, 0]], "invalid graph link"),
        (links + [links[0]], "invalid graph link"),
        ([[0, -1, 9]], "invalid graph request"),
        ([[0, 8, 9]] * 65537, "invalid graph request"),
    ):
        path.write_text(json.dumps({"kind": "graph", "initial": {"vertices": ids, "links": bad}}))
        assert reason in call("substrate", path, *flags, reject=True)
    assert "expected metal" in call("substrate", path, "--backend", "../fake", reject=True)
    command = ["project", "families"]
    plan = call(*command, "--plan", "SUB03", *flags)
    group = call(*command, "--run", "SUB03", *flags)[0]
    assert group["backend"] == backend and "invalid graph link" in group["diagnostic"]
    for key, arm in (("view", "reference"), ("null_view", "null")):
        assert group[key]["resources"]["plan"] == plan["cases"][0][arm]
        if device:
            assert group[key]["placement"]["backend"] == backend
    if device:
        assert "requires SUB03" in call(*command, "--run", "SUB07", *flags, reject=True)
        assert plan["cases"][0]["reference"]["buffers"]["device"] == 108
        assert plan["cases"][0]["null"]["buffers"]["device"] == 76

Path(receipt).write_text(
    json.dumps(
        {
            "schema": "biosphere.graph.v1",
            "backend": backend,
            "worker_sha256": sha(Path(worker).read_bytes()),
            "cases": cases,
            "negative_cases": 4,
            "family_control": group["diagnostic"],
            "status": "passed",
        },
        indent=2,
    )
    + "\n"
)
