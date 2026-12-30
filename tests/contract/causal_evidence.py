"""Installed MET11. Check matched counterfactuals independently of the report generator."""

import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def invoke(*args, fail=False):
    result = subprocess.run(
        [cli, "project", "causal-evidence", *args], capture_output=True, timeout=30, check=False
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
    from runtime import causal_evidence as ce
    from runtime.plan import digest

    cli = tmp / "bin/biosphere"
    preview = invoke("--preview")
    report = invoke()
    assert preview == {k: report[k] for k in ("design", "design_sha256")}
    assert digest(preview["design"]) == preview["design_sha256"]
    path = tmp / "report.json"
    path.write_text(json.dumps(report))
    assert invoke("--verify", path) == {"verified": True}
    parents = report["parents"]
    training = report["training"]
    assert len(parents) == 32 and len(training) == 16
    assert len({digest(p["cells"]) for p in parents + training}) == 48
    sites = {"proxy": 0, "gate": 23, "support": 17}
    for key, site in sites.items():
        deltas = []
        correct = 0
        if key != "support":
            learned = []
            for bit in range(2):
                labels = [p["outcome"] for p in training if p["cells"][site] == bit]
                learned.append(int(sum(labels) * 2 >= len(labels)))
            assert report["prediction"][key]["predictions"] == learned
        for p in parents:
            cells = p["cells"]
            assert cells[24] == 0 and cells[0] == cells[23]
            reads = [16, 17, 18, 23, 25, 30, 31, 32, 24]
            count = sum(cells[i] for i in reads)
            expected = int(count == 3)
            dep = p["dependency"]
            assert [r["site"] for r in dep["reads"]] == reads
            assert [r["value"] for r in dep["reads"]] == [cells[i] for i in reads]
            assert dep["key"] == [1, "life", 24] and dep["live_neighbors"] == count
            assert dep["write"]["value"] == expected == p["outcome"]
            assert dep["direct"][key] == (site in reads)
            if key != "support":
                correct += learned[cells[site]] == expected
            test = p["intervention"]["tests"][key]
            assert (
                test["matched"]
                and test["sham"]["trajectory"] == p["intervention"]["control"]["trajectory"]
            )
            assert test["sham"]["endpoint"] == expected
            assert test["sham"]["edit"] == {"site": site, "old": cells[site], "new": cells[site]}
            assert test["treatment"]["edit"] == {
                "site": site,
                "old": cells[site],
                "new": 1 - cells[site],
            }
            new = count + (1 - 2 * cells[site] if site in reads else 0)
            assert test["treatment"]["endpoint"] == int(new == 3)
            deltas.append(int(new == 3) - expected)
            assert deltas[-1] == test["delta"]
        if key != "support":
            assert correct == report["prediction"][key]["correct"] == 32
            assert report["prediction"][key]["phi"] == 1
        estimate = report["contrasts"][key]["estimate"]
        assert estimate["parents"] == 32
        assert (estimate["positive"], estimate["negative"], estimate["unchanged"]) == {
            "proxy": (0, 0, 32),
            "gate": (17, 15, 0),
            "support": (0, 15, 17),
        }[key]
        mean = Fraction(sum(deltas), 32)
        assert Fraction(estimate["mean"]) == mean
        lo, hi = estimate["interval"]
        assert math.isclose((lo + hi) / 2, float(mean), abs_tol=1e-14)
        assert math.isclose(2 * math.exp(-32 * ((hi - lo) / 2) ** 2 / 2), 0.05)
    # A different non-target byte invalidates a sham even if its endpoint agrees.
    real = ce.branch

    def broken(cells, edits, *args):
        raw = bytearray(real(cells, edits, *args))
        if edits and edits[0]["site"] == 17 and edits[0]["old"] == edits[0]["new"]:
            raw[50] ^= 1
        return bytes(raw)

    with patch.object(ce, "branch", broken):
        p = parents[0]
        p["intervention"] = ce.paired(p["cells"], ce.oracle(p["cells"]), {}, None, None)
    bad = p["intervention"]["tests"]["support"]
    assert bad["first_mismatch"]["site"] == 1 and bad["delta"] is None
    assert ce.infer(parents, "support") == {"failed": [p["parent"]], "estimate": None}
    assert ce.infer(parents, "proxy") == report["contrasts"]["proxy"]
    try:
        ce.infer([parents[0], *parents[:-1]], "gate")
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate parent counted twice")
    path.write_text(json.dumps(report))
    invoke("--verify", path, fail=True)
