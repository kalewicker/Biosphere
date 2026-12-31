"""SUB06 exact device allocation, independent shares and cross-provider continuation."""

import hashlib
import json
import random
import subprocess
import sys
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

cli, worker, backend, receipt = sys.argv[1:]
root = Path(__file__).resolve().parents[2]
limit = 2**63 - 1


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def oracle(stock, weights):
    demand = sum(weights)
    if stock >= demand:
        return list(weights)
    grants = [stock * w // demand for w in weights]
    ranks = sorted(range(len(weights)), key=lambda i: (-(stock * weights[i] % demand), i))
    for i in ranks[: stock - sum(grants)]:
        grants[i] += 1
    return grants


def packed(groups, reject=False):
    p = subprocess.run(
        [worker], input=json.dumps(groups), capture_output=True, text=True, check=False, timeout=45
    )
    assert p.returncode == (2 if reject else 0), (p.returncode, p.stderr)
    if reject:
        assert not p.stdout
        return
    report = json.loads(p.stdout)
    expected = [v for stock, weights in groups for v in oracle(stock, weights)]
    assert expected == report["grants"]
    place = report["placement"]
    assert place["backend"] == backend and place["device"] and place["runtime"]
    assert place["device_buffer_bytes"] == 64 * len(expected)
    assert place["dispatches"] == (2 if expected else 0)
    evidence.append(
        {
            "groups": len(groups),
            "requests": len(expected),
            "input": digest(groups),
            "grants": digest(expected),
            "placement": place,
        }
    )


def call(*args, reject=False):
    p = subprocess.run([cli, "project", *args], capture_output=True, check=False, timeout=30)
    assert p.returncode == (2 if reject else 0), p.stderr
    if reject:
        assert not p.stdout
        return p.stderr.decode()
    return json.loads(p.stdout)


def phase(doc, prior=None):
    path.write_text(json.dumps(doc))
    args = ["agents", path]
    if prior:
        args.append(prior)
    ref = call(*args)
    gpu = call(*args, "--backend", backend)
    placement = gpu.pop("placement")
    assert gpu == ref and placement["backend"] == backend
    return ref


evidence = []
packed([])
packed([[s, w] for w in product(range(4), repeat=3) for s in range(8)])
rng = random.Random(606)
packed(
    [[0, [1, 2]], [3, [2, 2]], [limit, [limit] * 3], [limit - 1, [limit, 0, 1]]]
    + [
        [rng.randrange(limit + 1), [rng.randrange(limit + 1) for _ in range(rng.randrange(1, 32))]]
        for _ in range(256)
    ]
)
packed([[limit, [limit] * 8192]])
for bad in ([[1, [limit + 1]]], [[1, [True]]], [[1, [1] * 8193]], [[1, []]]):
    packed(bad, True)

# A faulty worker must not be able to redirect a tied grant.
sys.path.insert(0, str(root))
from engines.coupled.agent_device import IntegerAllocator
from engines.coupled.ledger import Request

for grants in ([1, 2], [1, 1], [0, 3]):
    fake = {
        "grants": grants,
        "placement": {
            "backend": "metal",
            "operation": "agent.integer_shares.v1",
            "device": "test",
            "dispatches": 2,
            "device_buffer_bytes": 128,
        },
    }
    with patch(
        "engines.coupled.agent_device.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, json.dumps(fake), ""),
    ):
        try:
            IntegerAllocator(root, "metal")(
                [3], [0, 0], 2, [Request(0, i, i, 2) for i in range(2)], None
            )
        except ValueError:
            pass
        else:
            raise AssertionError("invalid worker response committed")

result = {
    "schema": "biosphere.agent.integer_shares.v1",
    "backend": backend,
    "vectors": evidence,
    "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
}
if backend != "host-test":
    with TemporaryDirectory() as folder:
        path = Path(folder) / "phase.json"
        example = json.loads((root / "examples/agents.json").read_bytes())
        first = phase(example)
        reverse = deepcopy(example)
        reverse["initial"]["agents"].reverse()
        reverse["phase"]["actions"].reverse()
        assert phase(reverse) == first
        prior = path.with_name("prior.json")
        prior.write_text(json.dumps(first))
        second = phase(json.loads((root / "examples/agents-next.json").read_bytes()), prior)
        assert second["receipt"]["transfers"][0]["accepted"] == 2
        assert second["receipt"]["inbox"]["b"][0]["value"] == 7
        path.write_text(json.dumps(example))
        prior.write_text(json.dumps(call("agents", path, "--backend", backend)))
        assert call("agents", root / "examples/agents-next.json", prior) == second
        multi = deepcopy(example)
        multi["phase"]["actions"] = [
            {
                "agent": a,
                "requests": [
                    {"id": a + s, "source": s, "amount": 2} for s in ("spring", "reserve")
                ],
            }
            for a in "ba"
        ]
        rows = phase(multi)["receipt"]["transfers"]
        assert [r["accepted"] for r in rows] == [1, 2, 1, 1]
        # Equal ports on a single agent are ranked by request ID.
        tied = deepcopy(multi)
        tied["phase"]["actions"] = [
            {
                "agent": "a",
                "requests": [{"id": k, "source": "spring", "amount": 2} for k in ("z", "c")],
            }
        ]
        tied["phase"]["actions"][0]["requests"].append(
            {"id": "ignored", "source": "spring", "amount": 5, "signal": 1}
        )
        tie_receipt = phase(tied)["receipt"]
        assert [(r["id"], r["accepted"]) for r in tie_receipt["transfers"]] == [("c", 2), ("z", 1)]
        assert tie_receipt["suppressed"] == ["ignored"]
        multi["initial"]["capacity"] = 3
        path.write_text(json.dumps(multi))
        assert "unreserved demand" in call("agents", path, "--backend", backend, reject=True)
        multi["phase"]["actions"][0]["requests"][0]["id"] = "aspring"
        path.write_text(json.dumps(multi))
        assert "duplicate request" in call("agents", path, "--backend", backend, reject=True)
        async_case = deepcopy(example)
        async_case["initial"]["activation"] = "asynchronous"
        async_case["phase"]["order"] = ["a", "b"]
        path.write_text(json.dumps(async_case))
        assert "synchronous integer" in call("agents", path, "--backend", backend, reject=True)
        rational = deepcopy(example)
        rational["initial"].update(resource="rational", capacity="5", stocks={"spring": "3"})
        for actor in rational["initial"]["agents"]:
            actor["store"] = "0"
        rational["phase"]["actions"] = []
        path.write_text(json.dumps(rational))
        assert "synchronous integer" in call("agents", path, "--backend", backend, reject=True)
        group = call("families", "--run", "SUB06", "--backend", backend)[0]
        assert group["view"]["placement"]["dispatches"] == 2
        assert group["null_view"]["placement"]["dispatches"] == 0
        result.update(
            first=digest(first),
            second=digest(second),
            multiple=digest(rows),
            tied=digest(tie_receipt),
            control=group["diagnostic"],
        )
Path(receipt).write_text(json.dumps(dict(result, status="passed"), indent=2) + "\n")
