"""Compare complete one- and four-thread CPU campaigns on the same Release build."""

import argparse
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

from grids import conditions, metadata, spread
from overhead import TREATMENTS, recipe


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(cli, point, threads):
    engine = point["engine"]
    with tempfile.TemporaryDirectory() as tmp:
        study = Path(tmp) / "study.json"
        root = Path(tmp) / "campaign"
        doc = dict(point["recipe"])
        doc["execution"] = dict(doc["execution"], cpu_threads=threads)
        study.write_text(json.dumps(doc))
        start = time.perf_counter_ns()
        subprocess.run([cli, "run", study, root], check=True, stdout=subprocess.PIPE, timeout=180)
        elapsed = time.perf_counter_ns() - start
        result = json.loads((root / "reports/summary.json").read_bytes())
        placement = result["placement"]
        if (
            placement["backend"] != "cpu"
            or placement["binary_sha256"] != point["worker_sha256"]
            or placement["cpu_threads"] != threads
            or placement["candidates"][0]["cpu_threads"] != threads
            or len(result["attempts"]) != len(TREATMENTS[engine])
        ):
            raise ValueError("wrong CPU execution")
        outputs = {}
        for job, trace in zip(result["runs"], result[engine], strict=True):
            if (
                job["run_id"] != trace["run_id"]
                or trace["placement"]["cpu_threads"] != threads
                or trace["dispatches"] != 256
                or trace["backend"] != "cpu"
            ):
                raise ValueError("wrong work or placement")
            snapshots = trace["sha256"]
            for tick, expected in snapshots.items():
                path = root / job["source"] / "output" / f"{tick}.{engine}"
                if sha(path.read_bytes()) != expected:
                    raise ValueError("snapshot mismatch")
            samples = trace["counts" if engine == "life" else "centers"]
            if len(samples) != 257:
                raise ValueError("incomplete sample history")
            outputs[job["treatment"]] = {
                "final": snapshots["256"],
                "trajectory": sha(json.dumps([samples, snapshots], sort_keys=True).encode()),
            }
        return {"threads": threads, "ns": elapsed, "outputs": outputs}


def summarize(point):
    pairs = point["pairs"]
    if len(pairs) != 8:
        raise ValueError("expected first use, warm-up and six paired trials")
    reference = pairs[0][0]["outputs"]
    if set(reference) != set(TREATMENTS[point["engine"]]):
        raise ValueError("missing treatment")
    speeds = []
    for i, pair in enumerate(pairs):
        if [row["threads"] for row in pair] != ([4, 1] if i % 2 else [1, 4]):
            raise ValueError("incorrect pair order")
        if any(row["outputs"] != reference or row["ns"] <= 0 for row in pair):
            raise ValueError("trajectory or timing mismatch")
        scalar, parallel = pair[::-1] if i % 2 else pair
        if i >= 2:
            speeds.append(scalar["ns"] / parallel["ns"])
    return {"speedup": spread(speeds)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    cli = directory / "biosphere"
    report = metadata(directory, None, "biosphere.threaded-grids.v1")
    report["cli_sha256"] = sha(cli.read_bytes())
    with args.output.open("x") as out:
        try:
            for engine in ("life", "field"):
                point = {
                    "engine": engine,
                    "recipe": recipe(directory, engine, "cpu", False),
                    "worker_sha256": sha((directory / f"biosphere-{engine}").read_bytes()),
                    "pairs": [],
                }
                report["points"].append(point)
                for i in range(8):
                    pair = []
                    point["pairs"].append(pair)
                    for threads in [4, 1] if i % 2 else [1, 4]:
                        pair.append(run(cli, point, threads))
                point["summary"] = summarize(point)
                print(engine, point["summary"])
            report["status"] = "complete"
        finally:
            report["after"] = conditions()
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")


if __name__ == "__main__":
    main()
