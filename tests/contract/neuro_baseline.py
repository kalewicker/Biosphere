"""R00 installed Apple profile. Run from any directory with a bin directory argument."""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def run(cli, *args, denied=None):
    p = subprocess.run(
        [cli, *args], capture_output=True, text=True, timeout=60, check=False
    )
    if denied:
        require(p.returncode == 2 and denied in p.stderr and not p.stdout, (args, p))
        return p.stderr.strip()
    require(p.returncode == 0, (args, p.stderr))
    return p.stdout


def rates(cli, fixture, tmp, backend):
    source = tmp / "input.json"
    prior = tmp / "snapshot.json"
    dispatches = 0

    def simulate(doc, previous=None):
        nonlocal dispatches
        source.write_text(json.dumps(doc))
        args = ["substrate", source]
        if previous is not None:
            prior.write_text(json.dumps(previous))
            args.append(prior)
        if backend == "metal":
            args.extend(["--backend", backend])
        result = json.loads(run(cli, *args))
        body = result["checkpoint"]["body"]
        require(body["version"] == 1, body)
        if backend == "metal":
            place = result["placement"]
            require(body["profile"] == "neural.sparse32.metal.v1", body)
            require(place["backend"] == backend and place["dispatches"] > 0, place)
            dispatches += place["dispatches"]
        else:
            require("profile" not in body and "placement" not in result, result)
        return result

    doc = json.loads(fixture.read_bytes())
    trained = simulate(doc)
    for step in doc["steps"]:
        del step["modulation"]
    frozen = simulate(doc)
    require(trained["activity"] == frozen["activity"] == [[0, 0.5], [-0.5, 0]], trained)
    weights = {}
    for name, result, expected in (
        ("trained", trained, [0.55, -1.025]),
        ("frozen", frozen, [0.5, -1]),
    ):
        edges = sorted(result["checkpoint"]["body"]["edges"], key=lambda e: e["id"])
        values = [e["weight"] for e in edges]
        require([e["id"] for e in edges] == [10, 20], edges)
        require(
            all(abs(x - y) <= 1e-6 for x, y in zip(values, expected, strict=True)),
            edges,
        )
        weights[name] = values

    doc["initial"]["edges"][0]["delay"] = 2
    step = doc["steps"][0]
    pending = simulate(dict(doc, steps=[step]))
    require(pending["checkpoint"]["body"]["tick"] == 1, pending)
    resumed = simulate({"kind": "neural", "steps": [step, step]}, pending)
    # Independent read-only consumer between two CLI processes.
    snapshot = json.loads(prior.read_bytes())
    observed = sum(x["activity"] ** 2 for x in snapshot["checkpoint"]["body"]["units"])
    require(observed == 0, snapshot)
    observed_resume = simulate({"kind": "neural", "steps": [step, step]}, snapshot)
    require(observed_resume["checkpoint"] == resumed["checkpoint"], observed_resume)
    full = simulate(dict(doc, steps=[step] * 3))
    require(
        pending["activity"] + resumed["activity"]
        == full["activity"]
        == [[0, 0], [0, 0], [0, 0.5]],
        full,
    )
    require(full["checkpoint"] == resumed["checkpoint"], resumed)
    return {
        "activity": trained["activity"],
        "weights": weights,
        "delayed": full["activity"],
        "tick3": full["checkpoint"]["sha256"],
        "dispatches": dispatches,
    }


def life(cli, fixture, tmp):
    source = fixture.read_text()
    errors = {}
    for provider in ("cuda", "rocm"):
        recipe = tmp / "unavailable.yaml"
        recipe.write_text(source.replace("backend: cpu", "backend: " + provider))
        errors[provider] = run(
            cli,
            "run",
            recipe,
            tmp / "denied",
            denied=f"required {provider} worker unavailable",
        )
        require(not (tmp / "denied").exists(), provider)
    expected = {
        "torus": (
            5,
            "3bced63ec3a6be295b981e22c0e1545980546947726fb1fa23323470eb27fa4b",
        ),
        "wall": (4, "63887b43089d632aa587cc01371bd6c8512ca9f9ae3e9e5afa97ab8c32e8dadc"),
    }
    baseline = None
    timings = {}
    for backend in ("cpu", "metal"):
        for cadence in (4, 2):
            recipe = tmp / "life.yaml"
            text = source.replace("backend: cpu", "backend: " + backend)
            text = text.replace(
                "every: 4, reducer: snapshot", f"every: {cadence}, reducer: snapshot"
            )
            recipe.write_text(text)
            campaign = tmp / (backend + "_stride_" + str(cadence))
            start = time.monotonic_ns()
            run(cli, "run", recipe, campaign)
            timings[campaign.name] = time.monotonic_ns() - start
            run(cli, "report", campaign)
            report = json.loads((campaign / "reports/summary.json").read_bytes())
            require(report["completed"] == 2 and report["backend"] == backend, campaign)
            arms = {r["run_id"]: r["treatment"] for r in report["runs"]}
            traces = {}
            for row in report["life"]:
                arm = arms[row["run_id"]]
                require(row["backend"] == backend and row["dispatches"] == 48, row)
                require((row["counts"][-1], row["sha256"]["48"]) == expected[arm], row)
                require(row["frames"] == list(range(0, 49, cadence)), row)
                traces[arm] = [
                    row["counts"],
                    {str(t): row["sha256"][str(t)] for t in range(0, 49, 4)},
                ]
            require(traces.keys() == expected.keys(), traces)
            if baseline is None:
                baseline = traces
            require(traces == baseline, campaign)
    digest = hashlib.sha256(json.dumps(baseline, sort_keys=True).encode()).hexdigest()
    return {
        "refusals": errors,
        "endpoints": expected,
        "traces_sha256": digest,
        "campaign_wall_ns": timings,
    }


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    cli = binary / "biosphere"
    examples = binary.parent / "share/biosphere/examples"
    probe = json.loads(run(binary / "biosphere-probe-metal"))
    require(
        probe["status"] == "passed"
        and probe.pop("output") == [3 * i + 7 for i in range(257)],
        probe,
    )
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        results = {
            b: rates(cli, examples / "sparse-neural.json", tmp, b)
            for b in ("cpu", "metal")
        }
        results["life"] = life(cli, examples / "life.yaml", tmp)
        print(json.dumps(dict(probe=probe, **results), indent=2))
