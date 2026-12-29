"""MET04 installed CLI, direct frequency-ratio oracle and native segment replay."""

import hashlib
import json
import math
import subprocess
import sys
import zlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory


def measure(source, *options, past=1, future=1, gap=0, error=None):
    if isinstance(source, list):
        doc = {
            "schema": "information-trace.v1",
            "run": "test",
            "projection": "observed",
            "clock": "tick",
            "values": source,
        }
        source = tmp / "trace.json"
        source.write_text(json.dumps(doc))
    p = subprocess.run(
        [
            cli,
            "project",
            "information",
            source,
            "--past",
            str(past),
            "--future",
            str(future),
            "--gap",
            str(gap),
            *options,
        ],
        capture_output=True,
        check=False,
        timeout=15,
    )
    if error:
        assert p.returncode and not p.stdout and error in p.stderr.decode(), p
        return None
    assert not p.returncode, p.stderr
    return json.loads(p.stdout)


def verify(table, left, right):
    pairs = Counter(zip(left, right, strict=True))
    x, y = Counter(left), Counter(right)
    n = len(left)
    expected = sum(c / n * math.log(n * c / (x[a] * y[b])) for (a, b), c in pairs.items())
    assert math.isclose(table["information"], expected, abs_tol=1e-14)
    assert table["joint_counts"] == [[list(a), list(b), c] for (a, b), c in sorted(pairs.items())]


def permute(words, domain):
    keys = [(hashlib.sha256(f"{domain}/7/{i}".encode()).digest(), x) for i, x in enumerate(words)]
    return [x for _, x in sorted(keys)]


def fixtures():
    constant = measure([5] * 10)
    assert constant["entropy"]["value"] == constant["observed_pairs"]["information"] == 0
    alternating = measure(examples / "alternating.json", "--circular")
    assert alternating["matched_pairs"] == 8
    assert (
        alternating["entropy"]["value"]
        == alternating["observed_pairs"]["information"]
        == math.log(2)
    )
    assert alternating["shifted_future"] == alternating["observed_pairs"]
    balanced = measure([0, 0, 1, 1], "--circular")
    assert balanced["entropy"]["value"] == math.log(2)
    assert balanced["observed_pairs"]["information"] == 0
    assert len(balanced["observed_pairs"]["joint_counts"]) == 4
    assert measure([1], "--circular")["observed_pairs"]["status"] == "insufficient_window"
    assert measure([])["entropy"]["value"] is None
    assert measure([None, None])["entropy"]["status"] == "missing"
    # Pair marginals must exclude the isolated extreme and never span a missing slot.
    partial = measure([0, 0, 0, 1, None, 99])
    assert partial["expected_pairs"] == 5 and partial["matched_pairs"] == 3
    assert partial["observed_pairs"]["past_entropy"] == 0 and partial["entropy"]["value"] > 0
    assert partial["compression"] == {"status": "missing", "value": None}
    assert measure([1, None, 2], gap=1)["observed_pairs"]["status"] == "missing"
    a = [0, 2, 0, 1, 1, 2, 0, 1, 2, 1, 0, 1, 1, 0, 0, 2, 0]
    for circular in (False, True):
        r = measure(
            a, "--seed", "7", *(["--circular"] if circular else []), past=2, future=3, gap=2
        )
        n = len(a) if circular else len(a) - 6
        left = [tuple(a[(i + j) % len(a)] for j in (0, 1)) for i in range(n)]
        right = [tuple(a[(i + j) % len(a)] for j in (4, 5, 6)) for i in range(n)]
        verify(r["observed_pairs"], left, right)
        verify(r["shuffled_future"], left, permute(right, "future"))
        verify(r["shifted_future"], left, right[n // 2 :] + right[: n // 2])
    assert measure(a, "--seed", "7", "--circular", past=2, future=3, gap=2) == r
    compressed = r["compression"]
    for name, items in (("observed", a), ("shuffled", permute(a, "sites")), ("repeated", a + a)):
        raw = b"".join(i.to_bytes(4, "little") for i in items)
        stream = zlib.compressobj(9, wbits=-15)
        total = len(stream.compress(raw) + stream.flush()) + 6
        assert compressed[name] == {
            "sites": len(items),
            "bytes": total,
            "bytes_per_site": total / len(items),
            "input_sha256": hashlib.sha256(raw).hexdigest(),
        }
    assert compressed["header_bytes"] + compressed["trailer_bytes"] == 6
    options = ["--training", "4", "--bins", "2"]
    for tail in ([1.5, 2, 1, 2], [1.5, 1e30, -3, 15]):
        result = measure([1, 3, 1.5, 2.5, *tail], *options)
        assert result["quantizer"]["edges"] == [1.5] and result["samples"] == 4
        assert result["compression"] == measure([0, 1, 0, 1])["compression"]
    measure([0, None, 1, 0, 2], *options, error="incomplete training")
    measure([0, 0, 1, 1], *options, error="invalid training")
    for invalid in (-1, True, 2**32, 0.5):
        measure([invalid], error="unsigned")
    measure([1] * 10000, past=64, future=64, error="window budget")
    measure([0, 1], gap=-1, error="invalid predictive")


def native():
    for name in ("life", "gray-scott"):
        campaign = tmp / name
        subprocess.run(
            [cli, "run", examples / (name + ".yaml"), campaign], check=True, capture_output=True
        )
        observe = json.loads(subprocess.check_output([cli, "observe", campaign]))
        a = observe["attempts"][0]
        s = a["series"][0]
        measure(campaign, error="select exactly one")
        options = ["--attempt", a["attempt_id"], "--observer", s["observer"]]
        if name == "gray-scott":
            measure(campaign, *options, error="training prefix")
            options += ["--training", "6", "--bins", "3"]
        result = measure(campaign, *options)
        assert result == measure(campaign, *options, "--replay")
        assert result["source"]["run_id"] == a["run_id"]
        assert result["source"]["manifest_sha256"] == a["manifest_sha256"]
        direct = measure([row["value"] for row in s["samples"]], *options[4:])
        del result["source"], direct["source"]
        assert result == direct
        if name == "gray-scott":
            child = tmp / "child"
            subprocess.run([cli, "restore", campaign, "8", child], check=True, capture_output=True)
            restored = measure(child, *options[2:], "--replay")
            assert restored["source"]["inherited_samples"] == 8
            assert restored["source"]["restore"]["tick"] == 8
            del restored["source"]
            assert restored == result

    stopped = tmp / "growth"
    status = subprocess.run(
        [cli, "run", examples / "growth.yaml", stopped], check=False, capture_output=True
    )
    assert status.returncode in (0, 1)
    partial = measure(stopped, "--replay")
    assert partial["source"]["right_censored"]
    assert partial["source"]["missing_reasons"] == [[5, "edge_capacity"]]
    assert partial["matched_pairs"] == 4 and partial["expected_pairs"] == 5
    assert partial["compression"]["status"] == "missing"


with TemporaryDirectory() as directory:
    tmp = Path(directory)
    prefix = tmp / "install"
    subprocess.run(
        ["cmake", "--install", Path(sys.argv[1]).resolve().parent, "--prefix", prefix],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cli = prefix / "bin/biosphere"
    examples = prefix / "share/biosphere/examples"
    fixtures()
    native()
