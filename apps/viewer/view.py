"""Read native Biosphere recordings without opening the catalog or taking the campaign lease."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import time

from preview import PreviewRing

TEMPLATE = Path(__file__).with_name("viewer.html")
EXT = {"life": "life", "field": "field", "hypergraph": "hg"}


def decode(raw, kind, tick):
    if kind == "hypergraph":
        magic, _, batch, _, _, n = struct.unpack_from("<8s5I", raw)
        if magic != b"BSHGRF01" or batch != tick or len(raw) != 28 + n*16:
            raise ValueError("invalid hypergraph checkpoint")
        # Bound layout work independently of the simulated population.
        return dict(total=n, edges=list(struct.iter_unpack("<4I", raw[28:28+16*12])))
    if kind == "life":
        magic, w, h, boundary, at = struct.unpack_from("<8sIIIQ", raw)
        cells = raw[28:]
        if magic != b"BSLIFE01" or at != tick or boundary > 1 or any(x > 1 for x in cells):
            raise ValueError("invalid Life frame")
        values = list(cells)
    else:
        magic, w, h, at = struct.unpack_from("<8s3I", raw)
        if magic != b"BSGRAY01" or at != tick:
            raise ValueError("invalid field frame")
        values = [v for _, v in struct.iter_unpack("<ff", raw[36:])]
        if not all(map(math.isfinite, values)):
            raise ValueError("nonfinite field")
    if not w or not h or w*h != len(values):
        raise ValueError("invalid grid dimensions")
    return dict(width=w, height=h, values=values)


def collect(root, lock, summary, cache=None):
    kind = lock["profile"]
    if kind not in EXT:
        raise ValueError("requires a Life, field or hypergraph campaign")
    complete = summary is not None
    if complete and summary["campaign_id"] != lock["campaign_id"]:
        raise ValueError("campaign identity mismatch")
    runs = []
    remaining = 2_000_000
    for job in lock["jobs"]:
        run = job["run_id"]
        attempt = root / "runs" / run / "attempts/1"
        folder = attempt / "output"
        trace = {}
        if complete:
            outcome = json.loads((attempt / "outcome.json").read_bytes())
            if outcome["state"] not in ("completed", "stopped") or outcome["run_id"] != run:
                raise ValueError("requires completed or stopped recordings")
            evidence = (folder / "evidence.json").read_bytes()
            if hashlib.sha256(evidence).hexdigest() != outcome["evidence_sha256"]:
                raise ValueError("evidence digest mismatch")
            trace = json.loads(evidence)
            ticks = trace["checkpoints" if kind == "hypergraph" else "frames"]
            if not ticks:
                raise ValueError("no recorded frames in this interval")
        else:
            ticks = sorted(int(p.stem) for p in folder.glob("*." + EXT[kind])
                           if p.stem.isdecimal() and (kind != "hypergraph" or
                           p.with_suffix(".manifest.json").is_file()))
            if kind == "life":
                # Rolling checkpoint-only files can retire while the reader is attached.
                every = next(o["every"] for o in lock["recipe"]["record"]["observations"]
                             if o["reducer"] == "snapshot")
                ticks = [t for t in ticks if t % every == 0]
        frames = {}
        for t in ticks:
            path = folder / f"{t}.{EXT[kind]}"
            remaining -= path.stat().st_size
            if remaining < 0:
                raise ValueError("preview exceeds 2 MB of source frames, reduce recording density")
            if cache is not None and path in cache:
                frames[t] = cache[path]
                continue
            raw = path.read_bytes()
            if complete and hashlib.sha256(raw).hexdigest() != trace["sha256"][str(t)]:
                raise ValueError(f"frame digest mismatch at {t}")
            frames[t] = decode(raw, kind, t)
            if cache is not None:
                cache[path] = frames[t]
        forkable = []
        pre = None
        if complete and kind == "life":
            if "fork" in lock:
                journal = trace["journal"]
                if json.loads((folder / "journal.json").read_bytes()) != journal:
                    raise ValueError("branch journal mismatch")
                original = (attempt / "restore.life").read_bytes()
                if hashlib.sha256(original).hexdigest() != journal["pre_intervention"]["sha256"]:
                    raise ValueError("pre-intervention digest mismatch")
                pre = decode(original, kind, trace["start"])
            else:
                stop = lock["recipe"]["execution"]["stop"]["at"]
                forkable = [t for t in ticks if t < stop and t in trace["checkpoints"]]
        runs.append(dict(name=job["treatment"], seed=job["seed"], forkable=forkable, pre=pre,
                         frames=frames, start=trace.get("start", 0),
                         counts=trace.get("counts", []), reason=trace.get("stop_reason")))
    return dict(kind=kind, study=lock["recipe"]["study"],
                backend=lock.get("placement", lock["recipe"]["execution"])["backend"],
                fork=lock.get("fork", {}).get("plan") if complete else None,
                runs=runs, comparison=(summary or {}).get("comparison"), recorded=complete)


def render(data):
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", payload).encode("utf-8")


def write_page(path, page):
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as f:
        f.write(page)
    os.replace(f.name, path)


def display(dest, ring):
    while (lease := ring.acquire()) is not None:
        try:
            write_page(dest, ring.read(lease))
        finally:
            ring.release(lease)
        print("Preview generation", lease.generation, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("html", type=Path)
    parser.add_argument("--follow", action="store_true", help="attach before launch, exit at report")
    args = parser.parse_args()
    root = args.campaign.resolve()
    dest = args.html.resolve()
    if dest.is_relative_to(root) or dest.exists() or dest.suffix != ".html":
        parser.error("choose a new .html file outside the campaign")
    report = root / "reports/summary.json"
    if args.follow:
        write_page(dest, render(dict(recorded=False, runs=[])))
        print("Waiting for campaign", flush=True)
        previous = None
        cache = {}
        lock = None
        ring = PreviewRing()
        with ThreadPoolExecutor(max_workers=1) as pool:
            reader = pool.submit(display, dest, ring)
            try:
                while not report.exists():
                    if reader.done():
                        reader.result()
                    if (root / "study.lock.json").exists():
                        if lock is None:
                            lock = json.loads((root / "study.lock.json").read_bytes())
                        data = collect(root, lock, None, cache)
                        if data != previous and any(r["frames"] for r in data["runs"]):
                            ring.publish(render(data))
                            previous = data
                    time.sleep(0.005 if previous is None else 0.05)
            finally:
                ring.close()
            reader.result()
        print("Preview pages", json.dumps(dict(offered=ring.offered, dropped=ring.dropped,
                                               consumed=ring.consumed)))
    lock = json.loads((root / "study.lock.json").read_bytes())
    data = collect(root, lock, json.loads(report.read_bytes()))
    write_page(dest, render(data))
    print("Recorded", sum(len(r["frames"]) for r in data["runs"]), "frames")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, struct.error) as exc:
        raise SystemExit(f"viewer: {exc}") from exc
