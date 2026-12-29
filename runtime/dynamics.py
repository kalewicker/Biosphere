"""Checkpoint-matched Life dynamics with dense native replay."""

import hashlib
import tempfile
from pathlib import Path

from .plan import digest, file_id, require


def register(sub):
    parser = sub.add_parser(
        "dynamics", help="measure Life recurrence and checkpoint perturbation response"
    )
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--run", help="run ID or unique treatment")
    parser.add_argument("--at", required=True, type=int, help="retained checkpoint tick")
    parser.add_argument("--through", type=int, help="inclusive final tick")
    parser.add_argument("--seed", type=int, default=0, help="periodic motion control seed")
    parser.add_argument(
        "--flip", type=int, nargs=2, metavar=("X", "Y"), help="flip one cell at the checkpoint"
    )
    parser.add_argument(
        "--fit", type=int, nargs=2, metavar=("START", "END"), help="elapsed ticks, exclusive end"
    )
    parser.add_argument(
        "--band",
        type=int,
        nargs=2,
        metavar=("LOW", "HIGH"),
        help="Hamming counts, exclusive upper bound",
    )
    parser.add_argument("--tolerance", type=int, help="maximum recovered Hamming count")
    parser.add_argument("--hold", type=int, help="required consecutive recovered ticks")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def execute(args):
    from science.measurements import dynamics

    from . import attribution, provenance
    from .frames import decode

    policy = {k: getattr(args, k) for k in ("fit", "band", "tolerance", "hold")}
    require(
        all((v is None) == (args.flip is None) for v in policy.values()),
        "supply --flip, --fit, --band, --tolerance and --hold together",
    )
    require(0 <= args.seed < 2**64, "invalid motion seed")
    trace_worker = args.bin / "biosphere-trace"
    worker = args.bin / "biosphere-life"
    kind, job, _, origin, out, evidence, lines = provenance.replay(
        trace_worker, args.campaign, args.run
    )
    require(kind == "life", "expected a CPU Life campaign")
    start = args.at
    end = job["stop"] if args.through is None else args.through
    require(
        start in evidence["checkpoints"] and evidence["start"] <= start < end <= job["stop"],
        "choose a retained checkpoint and a later recorded tick",
    )
    raw = (out / f"{start}.life").read_bytes()
    frame = decode("life", raw, start, None)
    p = job["model"]["parameters"]
    w, h = frame.width, frame.height
    size = w * h
    require(
        sha(raw) == evidence["sha256"][str(start)]
        and (w, h, frame.periodic) == (p["width"], p["height"], p["boundary"] == "periodic"),
        "invalid source checkpoint",
    )
    offset = (start - evidence["start"]) * size
    require(len(lines) == size * (job["stop"] - evidence["start"] + 1), "incomplete Life trace")
    dense = bytes(
        int(line.split()[-1]) for line in lines[offset : offset + (end - start + 1) * size]
    )
    frames = [dense[i : i + size] for i in range(0, len(dense), size)]
    require(frames[0] == raw[28:], "trace disagrees with checkpoint")
    plan = {
        "source": origin,
        "at": start,
        "through": end,
        "checkpoint_sha256": sha(raw),
        "width": w,
        "height": h,
        "boundary": p["boundary"],
        "clock": "tick",
        "motion_seed": args.seed,
        "flip": args.flip,
        "policy": policy if args.flip else None,
        "trace_worker": file_id(trace_worker),
        "worker": file_id(worker),
        "instrument": file_id(Path(dynamics.__file__)),
    }
    report = {
        "schema": "biosphere.dynamics.v1",
        "plan": plan,
        "plan_sha256": digest(plan),
        "trajectory_sha256": sha(dense),
        "recurrence": dynamics.recurrence(frames, w, h, frame.periodic),
    }
    if frame.periodic:
        control = dynamics.randomized_positions(frames, w, h, args.seed)
        report["motion_control"] = {
            "method": "motion.v1",
            "trajectory_sha256": sha(b"".join(control)),
            "recurrence": dynamics.recurrence(control, w, h, True),
        }
    else:
        report["motion_control"] = {"status": "unsupported"}
    if not args.flip:
        return report
    x, y = args.flip
    require(0 <= x < w and 0 <= y < h, "flip outside checkpoint")
    site = y * w + x
    dynamics.check_policy(size, **policy)
    old = frames[0][site]
    edit = {"site": site, "old": old, "new": 1 - old}
    with tempfile.TemporaryDirectory() as folder:
        inputs = [list(frames[0]), *frames[1:]]

        def arm(edits):
            return attribution.replay(
                worker, Path(folder) / "arm.json", job["model"], inputs, edits
            )

        # Independent native requests from the same immutable initial grid.
        replicas = [arm([]), arm([dict(edit, new=old)])]
        require(all(r == dense for r in replicas), "unperturbed replay disagrees with source")
        changed = arm([edit])

    def distances(other):
        return [
            sum(a != b for a, b in zip(dense[i : i + size], other[i : i + size], strict=True))
            for i in range(0, len(dense), size)
        ]

    distance = distances(changed)
    response = dynamics.response(distance, size=size, **policy)
    report["perturbation"] = {
        "edit": edit,
        "trajectory_sha256": sha(changed),
        "distance": "full_grid_hamming_cells",
        "unperturbed_arms": ["replay", "sham"],
        "unperturbed_sha256": [sha(r) for r in replicas],
        "samples": [
            {"tick": start + i, "elapsed": i, "distance": d, "unperturbed": list(null)}
            for i, (d, *null) in enumerate(zip(distance, *map(distances, replicas), strict=True))
        ],
        **response,
    }
    return report
