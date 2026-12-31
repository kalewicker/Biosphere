"""SUB07 predicate snapshots, competing reservations and cross-provider replay."""

import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli, worker, backend, receipt = sys.argv[1:]
root = Path(__file__).resolve().parents[2]
limit = 2**31 - 1
evidence = []


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def packed(stocks, rows, reject=False):
    p = subprocess.run(
        [worker],
        input=json.dumps([stocks, rows]),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert p.returncode == (2 if reject else 0), p.stderr
    if reject:
        assert not p.stdout
        return
    free = stocks.copy()
    expected = []
    for row in rows:
        costs = row[1::3]
        enabled = all(
            v >= max(c, l) and (not h or v < h)
            for v, c, l, h in zip(stocks, costs, row[2::3], row[3::3], strict=True)
        )
        take = (
            min([row[0]] + [v // c for v, c in zip(free, costs, strict=True) if c])
            if enabled
            else 0
        )
        free = [v - take * c for v, c in zip(free, costs, strict=True)]
        expected.append([enabled, take])
    report = json.loads(p.stdout)
    assert report["decisions"] == expected
    place = report["placement"]
    assert place["backend"] == backend and place["device"] and place["runtime"]
    assert place["dispatches"] == 2 and place["operation"] == "token.reserve.v1"
    assert place["device_buffer_bytes"] == 4 * (
        2 + 4 * len(rows) + 2 * len(stocks) + 3 * len(rows) * len(stocks)
    )
    evidence.append(
        {"input": digest([stocks, rows]), "decisions": digest(expected), "placement": place}
    )


# A later consumer joins two previously independent groups. The last rule
# reads the original first stock even after it has been exhausted.
packed(
    [7, 5, 9],
    [
        [2, 2, 0, 0, 0, 0, 0, 0, 0, 0],
        [1, 0, 0, 0, 2, 0, 0, 0, 0, 0],
        [4, 1, 0, 0, 1, 0, 0, 0, 0, 0],
        [2, 0, 7, 8, 0, 0, 0, 1, 0, 0],
    ],
)
packed([limit**2 - 1, 2**63 - 1], [[limit, limit, 0, 0, limit, 0, 0], [limit, 1, 0, 0, 0, 0, 0]])
rng = random.Random(707)
for m in (1, 31, 128):
    stocks = [rng.randrange(100) for _ in range(m)]
    rows = []
    for i in range(128):
        row = [rng.randrange(32)]
        for j in range(m):
            row.extend(
                [
                    rng.randrange(1, 7) if rng.randrange(m) < 2 else 0,
                    rng.randrange(60) if j == i % m else 0,
                    90 if j == (i + 1) % m else 0,
                ]
            )
        rows.append(row)
    packed(stocks, rows)
for bad in (
    [],
    [[1, 1]],
    [[1, 0, 0, -1]],
    [[1, True, 0, 0]],
    [[limit + 1, 1, 0, 0]],
    [[1, 1, 0, 0]] * 129,
):
    packed([2], bad, True)
packed([2**63], [[1, 1, 0, 0]], True)
result = {
    "backend": backend,
    "worker_sha256": hashlib.sha256(Path(worker).read_bytes()).hexdigest(),
    "cases": evidence,
}


def call(*args, reject=False):
    p = subprocess.run([cli, "project", *args], capture_output=True, check=False, timeout=30)
    assert p.returncode == (2 if reject else 0), p.stderr
    if reject:
        assert not p.stdout
        return p.stderr.decode()
    return json.loads(p.stdout)


if backend != "host-test":
    with TemporaryDirectory() as tmp:
        first = root / "examples/tokens.json"
        second = root / "examples/tokens-next.json"
        prior = Path(tmp) / "prior.json"
        flags = ["--backend", backend]
        cpu = call("tokens", first)
        device = call("tokens", first, *flags)
        prior.write_text(json.dumps(device))
        assert device.pop("placement")["backend"] == backend and device == cpu
        resumed = call("tokens", second, prior)
        prior.write_text(json.dumps(cpu))
        other = call("tokens", second, prior, *flags)
        assert other.pop("placement")["backend"] == backend and other == resumed
        case = json.loads(first.read_bytes())
        case["model"]["stocks"]["C"]["capacity"] = 1
        prior.write_text(json.dumps(case))
        assert "capacity exceeded" in call("tokens", prior, *flags, reject=True)
        family = call("families", "--run", "SUB07", *flags)[0]
        for view in ("view", "null_view"):
            assert family[view]["placement"]["dispatches"] == 2
        result.update(first=digest(cpu), second=digest(resumed), control=family["diagnostic"])
Path(receipt).write_text(json.dumps(dict(result, status="passed"), indent=2) + "\n")
