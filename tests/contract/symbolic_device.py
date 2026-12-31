"""SUB12 GPU matcher parity, ordered failure costs and portable quota stops."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from engines.symbolic.device import buffer_bytes, compile_patterns, execute
from engines.symbolic.reducer import reduce

sample = json.loads((root / "examples/symbolic.json").read_bytes())
cases = []


def compare(name, doc, prior=None):
    cpu = reduce(doc, prior)
    result = execute(doc, prior, worker, backend)
    place = result.pop("placement")
    assert result == cpu, (name, result["reason"], result["work"])
    assert place["backend"] == backend and place["device"] and place["runtime"]
    assert place["operation"] == "symbolic.match.v1" and place["group_width"] > 0
    _, patterns = compile_patterns(doc)
    n = doc["limits"]["nodes"]
    assert place["device_buffer_bytes"] <= buffer_bytes(patterns, n, n)
    if name:
        cases.append(
            {
                "case": name,
                "placement": place,
                "reason": cpu["reason"],
                "work": cpu["work"],
                "state": cpu["state_sha256"],
            }
        )
    return result, place


def limits(doc, **changes):
    return dict(doc, limits=dict(doc["limits"], **changes))


example, _ = compare("repeated", sample)
assert example["work"] == 20 and example["trace"][0]["path"] == [0]
a, b = ["A"], ["B"]
forward = {"id": "forward", "left": a, "right": b}
back = {"id": "back", "left": b, "right": a}
shared = dict(sample, initial=["Pair", a, a], rules=[forward])
first, _ = compare("shared", limits(shared, reductions=1))
assert first["state"]["nodes"][-1] == ["Pair", 2, 0]
full, _ = compare("resumed", shared, first)
assert full == reduce(shared)
failed, _ = compare("rollback", limits(shared, nodes=3))
assert failed["pending"]["path"] == [0] and len(failed["state"]["nodes"]) == 2
assert compare(None, shared, failed)[0] == full
loop = dict(sample, initial=a, rules=[forward, back])
stopped, place = compare("loop", limits(loop, work=77))
assert stopped["reason"] == "work" and not stopped["normal"] and place["matched_nodes"] == 2
grow = dict(sample, initial=a, rules=[dict(forward, right=["Pair", a, a])])
for field, cap in (("depth", 3), ("occurrences", 5)):
    assert compare(field, limits(grow, **{field: cap}))[0]["reason"] == field
nested = dict(
    sample,
    initial=["Pair", ["F", b, a], ["F", a, b]],
    rules=[
        {"id": "miss", "left": ["Pair", ["F", "$x", "$y"], ["F", "$x", "$y"]], "right": "$x"},
        {"id": "reverse", "left": ["Pair", ["F", "$x", "$y"], ["F", "$y", "$x"]], "right": "$y"},
        {"id": "later", "left": ["Pair", "$x", "$y"], "right": "$x"},
    ],
)
chosen, _ = compare("priority", nested)
assert chosen["trace"][0]["rule"] == "reverse" and chosen["trace"][0]["path"] == []
for i in range(1, chosen["work"]):
    interrupted, _ = compare(None, limits(nested, work=i))
    assert interrupted["reason"] == "work" and interrupted["work"] == i
    assert reduce(nested, interrupted) == chosen
compare("empty", dict(sample, rules=[]))


# A binary tree with 128 distinct eight-bit bit strings crosses tile boundaries.
def tree(values):
    if len(values) == 1:
        return values[0]
    half = len(values) // 2
    return ["Pair", tree(values[:half]), tree(values[half:])]


wide = limits(
    dict(
        sample,
        initial=tree([tree([a if i & (1 << j) else b for j in range(8)]) for i in range(128)]),
        rules=[{"id": "miss", "left": ["F", "$x", "$x"], "right": "$x"}],
    ),
    nodes=1024,
    occurrences=4096,
    work=10000,
)
large, place = compare("tiled", wide)
assert large["normal"] and place["dispatches"] >= 2 and place["matched_nodes"] > 128
many = dict(sample, initial=b, rules=[dict(forward, id=f"miss{i}") for i in range(127)] + [back])
last, _ = compare("last_rule", limits(many, reductions=1))
assert last["trace"][0]["rule"] == "back"
for patterns, rows in (
    ([[[0, 0, 129]]], [[1]]),
    ([[[0, 0, 1], [1, 0, 0]]], [[1]]),
    ([], [[1, 0]]),
    ([], [[1, -1]]),
):
    p = subprocess.run(
        [worker],
        input=json.dumps(patterns) + "\n" + json.dumps(rows) + "\n",
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert p.returncode == 2 and len(p.stdout.splitlines()) == 1

if backend != "host-test":
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "model.json"
        saved = Path(tmp) / "prior.json"

        def call(doc, previous=None, device=True, code=0):
            source.write_text(json.dumps(doc))
            args = [cli, "project", "symbolic", source]
            if previous is not None:
                saved.write_text(json.dumps(previous))
                args.append(saved)
            if device:
                args.extend(["--backend", backend])
            p = subprocess.run(args, capture_output=True, check=False, timeout=30)
            assert p.returncode == code, p.stderr
            if code == 2:
                assert not p.stdout
                return None
            return json.loads(p.stdout)

        prior = call(limits(shared, reductions=1), code=1)
        assert call(shared, prior, device=False) == full
        for checkpoint in (first, prior):
            result = call(shared, checkpoint)
            assert result.pop("placement")["backend"] == backend and result == full
        forged = deepcopy(prior)
        forged["trace"][0]["path"] = [1]
        call(shared, forged, code=2)
        call(dict(sample, rules=[dict(forward, right="$z")]), code=2)
        group = json.loads(
            subprocess.check_output(
                [cli, "project", "families", "--run", "SUB12", "--backend", backend], timeout=30
            )
        )[0]
        assert (
            group["view"]["placement"]["backend"]
            == group["null_view"]["placement"]["backend"]
            == backend
        )

Path(receipt).write_text(
    json.dumps(
        {
            "backend": backend,
            "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
            "cases": cases,
            "interrupted_prefixes": chosen["work"] - 1,
            "status": "passed",
        },
        indent=2,
    )
    + "\n"
)
