"""Select one committed native series or a regular discrete trace for MET04."""

import json
from pathlib import Path

from .plan import read, require, unique


def register(sub):
    parser = sub.add_parser("information", help="measure predictive information and compression")
    parser.add_argument("source", type=Path, help="native campaign directory or trace JSON")
    parser.add_argument("--attempt")
    parser.add_argument("--observer")
    parser.add_argument("--replay", action="store_true", help="verify sealed observation segments")
    for key in ("past", "future", "gap"):
        parser.add_argument("--" + key, type=int, required=True)
    parser.add_argument("--circular", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--training", type=int, help="prefix length used only for fitting bin edges"
    )
    parser.add_argument("--bins", type=int)


def native(args):
    from biosphere import Client, ClientError

    try:
        report = Client(args.bin / "biosphere").observe(args.source, replay=args.replay)
    except ClientError as exc:
        raise ValueError(str(exc)) from exc
    matches = [
        (a, s)
        for a in report["attempts"]
        if args.attempt is None or args.attempt == a["attempt_id"]
        for s in a["series"]
        if args.observer is None or args.observer == s["observer"]
    ]
    require(len(matches) == 1, "select exactly one series with --attempt and --observer")
    attempt, series = matches[0]
    rows = series["samples"]
    origin = rows[0]["window"][0] if rows else None
    for i, row in enumerate(rows):
        require(
            row["ordinal"] == i
            and row["window"] == [origin + i, origin + i + 1]
            and row["status"] == ("missing" if row["value"] is None else "valid"),
            "invalid observation sequence",
        )
    context = {
        k: report[k] for k in ("campaign_id", "study_sha256", "horizon", "profile", "backend")
    }
    context.update(
        {k: v for k, v in attempt.items() if k not in ("series", "resources", "activity")}
    )
    context.update({k: v for k, v in series.items() if k != "samples"})
    context["origin"] = origin
    context["inherited_samples"] = sum(row["inherited"] for row in rows)
    context["missing_reasons"] = [
        [row["ordinal"], row["reason"]] for row in rows if row["status"] == "missing"
    ]
    return context, [row["value"] for row in rows]


def execute(args):
    from science.measurements.information import analyze

    if args.source.is_dir():
        source, values = native(args)
    else:
        require(
            not args.replay and args.observer is None and args.attempt is None,
            "native options require a campaign",
        )
        source = json.loads(read(args.source), object_pairs_hook=unique)
        require(
            isinstance(source, dict)
            and source.keys() == {"schema", "run", "clock", "projection", "values"}
            and source["schema"] == "information-trace.v1"
            and all(
                isinstance(source[k], str) and source[k].strip()
                for k in ("run", "clock", "projection")
            ),
            "invalid trace",
        )
        values = source.pop("values")
        source["origin"] = 0
    result = analyze(
        values,
        past=args.past,
        future=args.future,
        gap=args.gap,
        circular=args.circular,
        seed=args.seed,
        training=args.training,
        bins=args.bins,
    )
    result["source"] = source
    return result
