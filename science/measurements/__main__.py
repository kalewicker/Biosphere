"""Offline observe-only commands. All output goes to a new, separate directory."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from . import analyze, require
from .recordings import load, recompute
from .campaign import observe


def dump(value):
    return json.dumps(value, allow_nan=False, indent=2, sort_keys=True)+"\n"


def text(value):
    return str(value).replace("|", "&#124;").replace("<", "&lt;").replace("\n", " ")


def display(metric):
    value = metric["value"]
    if metric["status"] != "valid":
        return metric["status"]
    return f"{value:.10g}" if isinstance(value, float) else str(value)


def markdown(report):
    lines = ["# Biosphere · Observation report", "",
             "Observe mode only. Natural logarithms, divergence in nats. "
             "Regime labels describe finite windows. Samples from one history are correlated.", ""]
    for r in report["runs"]:
        regime, source = r["regime"], r.get("provenance", {})
        title = source.get("treatment", r["run"])
        lines.extend([f"## {text(title)} · {regime['primary']}", "",
                      f"Run `{text(r['run'])}` · Producer `{text(r['producer'])}` · "
                      f"Vocabulary `{text(r['vocabulary_version'])}`", "",
                      f"Clock {text(r['clock'])} · Cadence {r['every']} · "
                      f"Survival {r['survival_intervals']} intervals · "
                      f"Common sample size {r['equal_sample_size'] or 'undefined'}", ""])
        if source:
            lines.extend([f"Source state {text(source.get('state', 'unavailable'))} · "
                          f"Reason {text(source.get('reason', r.get('failure', 'unavailable')))}", ""])
        if regime["candidates"]:
            lines.extend(["Evidence flags · " + ", ".join(regime["candidates"]), ""])
        if regime["reasons"]:
            lines.extend(["Abstained because of " + ", ".join(map(text, regime["reasons"])) + ".", ""])
        lines.extend(["Evidence `" + text(json.dumps(regime["evidence"], sort_keys=True)) + "`", "",
                      "| Time | Total | Richness | Effective diversity | Equal-sample richness | "
                      "JS divergence | Newly retained | Pending |", "|---:|---:|---:|---:|---:|---:|---|---|"])
        for m in r["measurements"]:
            novelty = m["novelty"]
            fields = [str(m["time"])] + [display(m[k]) for k in (
                "total", "richness", "effective_diversity", "equal_sample_richness", "js_divergence")]
            for k in ("retained", "pending"):
                fields.append(", ".join(novelty["value"][k]) or "—" if novelty["value"] else novelty["status"])
            lines.append("| " + " | ".join(map(text, fields)) + " |")
        lines.append("")
    return "\n".join(lines)


def verify(folder):
    result = recompute(folder)
    require(dump(result) == (folder / "report.json").read_text(encoding="utf-8"), "measurement mismatch")
    require(markdown(result) == (folder / "report.md").read_text(encoding="utf-8"), "report mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    for name in ("evaluate", "observe"):
        sub = modes.add_parser(name)
        sub.add_argument("source", type=Path)
        sub.add_argument("output", type=Path)
        sub.add_argument("--survival", type=int, default=2)
    replay = modes.add_parser("recompute")
    replay.add_argument("source", type=Path)
    replay.add_argument("output", type=Path)
    replay.add_argument("--expect-series")
    modes.add_parser("verify").add_argument("output", type=Path)
    args = parser.parse_args()
    dest = args.output.resolve()
    if args.command == "verify":
        result = verify(dest)
    else:
        require(not dest.exists() and not dest.is_relative_to(args.source.resolve()),
                "choose a new output directory outside the input")
        if args.command == "recompute":
            metadata, raw, result = load(args.source, args.expect_series)
        else:
            if args.command == "observe":
                data = observe(args.source)
            else:
                doc = json.loads(args.source.read_bytes())
                require(doc["version"] == 1 and set(doc) == {"version", "series"}, "expected v1 series")
                data = doc["series"]
            meta, rows, result = analyze(data, args.survival)
            raw = "".join(json.dumps(row, sort_keys=True, allow_nan=False)+"\n" for row in rows).encode()
            meta["histograms_sha256"] = hashlib.sha256(raw).hexdigest()
            metadata = dump(meta).encode()
            result["series_sha256"] = hashlib.sha256(metadata).hexdigest()
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            path = Path(tmp) / "export"
            path.mkdir()
            (path / "series.json").write_bytes(metadata)
            (path / "histograms.jsonl").write_bytes(raw)
            (path / "report.json").write_bytes(dump(result).encode())
            (path / "report.md").write_bytes(markdown(result).encode())
            verify(path)
            path.rename(dest)
    for run in result["runs"]:
        print(run["run"], run["regime"]["primary"], *run["regime"]["reasons"])
    print(dest / "report.md")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, OverflowError, struct.error) as exc:
        raise SystemExit(f"measurement: {exc}")
