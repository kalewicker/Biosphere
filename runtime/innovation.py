"""Read structural censuses from JSON, a native campaign or a verified event window."""

import json
from pathlib import Path

from .plan import digest, encode, file_id, read, require, unique


def register(sub):
    parser = sub.add_parser("innovation", help="measure persistence of structural classes")
    parser.add_argument("source", type=Path, help="E06 dataset, native campaign or event archive")
    parser.add_argument("--recording", action="store_true", help="use a complete event archive")
    parser.add_argument("--expect", help="pin the event archive head")
    parser.add_argument("--survival", type=int, required=True, help="subsequent complete windows")
    parser.add_argument("--radius", type=int, default=0, help="integer descriptor radius")
    parser.add_argument("--seed", type=int, required=True, help="shuffled label control")


def recording(path, expected):
    from . import complexity, segments

    with segments.verified(path, expected) as (header, rows):
        require(header["status"] == "complete", "complete recording required")
        plan = header["plan"]
        require(plan["engine"] in ("life", "hg"), "unsupported structural detector")
        result = complexity.analyze(plan, rows, 0)
    require("detector" in result, "unsupported structural detector")
    # Construction observations are stored in frame order. Use census sizes, never parse IDs.
    at = 0
    samples = []
    for frame in result["timeline"]:
        end = at + frame["instances"]
        objects = [{"id": n["id"], "type_id": n["type"]} for n in result["observations"][at:end]]
        samples.append({"time": frame["tick"], "objects": objects, "total": frame["instances"]})
        at = end
    require(at == len(result["observations"]), "inconsistent detector census")
    vocabulary = {key: encode(value) for key, value in result["vocabulary"].items()}
    return {
        "run": header["head"],
        "producer": result["detector"],
        "vocabulary_version": result["detector"],
        "types": vocabulary or {"unoccupied": "empty detector vocabulary"},
        "clock": "tick" if plan["engine"] == "life" else "batch",
        "samples": samples,
        "provenance": {
            "head": header["head"],
            "sources": plan["sources"],
            "start": plan["start"],
            "through": plan["through"],
        },
    }


def execute(args):
    from science.measurements import campaign, histograms, information, innovation

    modules = [innovation, histograms, information]
    if args.recording:
        from . import complexity

        modules.append(complexity)
        data = [recording(args.source, args.expect)]
    else:
        require(args.expect is None, "--expect requires --recording")
        if args.source.is_dir():
            modules.append(campaign)
            data = campaign.observe(args.source)
        else:
            doc = json.loads(read(args.source), object_pairs_hook=unique)
            require(
                isinstance(doc, dict)
                and doc.keys() == {"version", "series"}
                and doc["version"] == 1,
                "expected v1 census dataset",
            )
            data = doc["series"]
    report = innovation.analyze(data, survival=args.survival, seed=args.seed, radius=args.radius)
    report["input_sha256"] = digest(data)
    report["code_sha256"] = {m.__name__: file_id(Path(m.__file__)) for m in modules}
    report["code_sha256"][__name__] = file_id(Path(__file__))
    return report
