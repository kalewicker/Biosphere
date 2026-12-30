"""Versioned observations, specimen provenance, restoration and isolation assays."""

import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from .detectors import components, forecast, matches, score, shift, templates, track
from .worlds import CELL, CFG, F, H, L, N, W, digest, field, life, require, sources


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def mask(raw):
    return frozenset(i for i, v in enumerate(raw) if v)


def paste(sites):
    return bytes(i in sites for i in range(N * N))


def analyze_life(runs):
    cut = L["capture"]
    bank = templates(
        {
            "glider": list(map(mask, runs["glider"][:4])),
            "beacon": list(map(mask, runs["beacon"][:2])),
        },
        N,
        N,
    )
    claims = {}
    for name in L["offsets"]:
        frames = list(map(mask, runs[name]))
        for version, detect, period in (
            ("components-v1", lambda sites: components(sites, N, N), 0),
            ("template-v1", lambda sites: matches(sites, bank), L["max_period"]),
        ):
            key = f"{name}/{version}"
            prefix = track(key, frames[: cut + 1], detect)
            prediction = forecast(prefix, L["stop"], N, period)
            claims[key] = {
                "history": track(key, frames, detect),
                "fit_through": cut,
                "forecast": prediction,
                "score": score(prediction, frames[cut + 1 :]),
            }
    return claims


def values(raw):
    return [v for _, v in CELL.iter_unpack(raw[36:])]


def analyze_field(frames):
    claims = {}
    for version in ("absolute-v1", "relative-v1"):
        key = f"field/{version}"
        masks = []
        for raw in frames:
            vs = values(raw)
            threshold = F["absolute_v"] if version == "absolute-v1" else max(vs) * F["relative_v"]
            masks.append({i for i, v in enumerate(vs) if v > 0 and v >= threshold})
        claims[key] = {"history": track(key, masks, lambda sites: components(sites, W, H))}
    return claims


def card(name, frames, sites):
    profile = F if name == "field" else L
    cut = profile["capture"]
    return {
        "scene": name,
        "branch": "intact",
        "interval": [cut, profile["stop"]],
        "context": "two channels, periodic stencil, intact and halo assays"
        if name == "field"
        else "blank periodic torus, B3/S23",
        "rationale": "peak isolation against random center"
        if name == "field"
        else "test persistence of exact phase occurrences",
        "mapping": "row-major positions, no simulation IDs",
        "selector": "maximum-v-v1" if name == "field" else "template-v1",
        "sites": sites,
        "checkpoint": frames[cut].hex(),
        "source_sha256": [digest(x) for x in frames],
        "format": "BSGRAY01" if name == "field" else "binary-u8-row-major",
        "restoration": "cpu-exact-v1",
    }


def preserve(runs, claims):
    cards = {}
    for name in L["offsets"]:
        nodes = claims[f"{name}/template-v1"]["history"][L["capture"]]["nodes"]
        sites = [n["sites"] for n in nodes]
        require(len(sites) == len(L["offsets"][name]), "incomplete template capture")
        cards[name] = card(name, runs[name], sites)
    vs = values(runs["field"][F["capture"]])
    peak = vs.index(max(vs))
    cards["field"] = card("field", runs["field"], [[peak]])
    return {"design": CFG, "cards": cards}


def restore(bundle, bin_dir):
    require(encode(bundle["design"]) == encode(CFG), "incompatible model")
    restored = {}
    for name, c in bundle["cards"].items():
        start, end = c["interval"]
        raw = bytes.fromhex(c["checkpoint"])
        if name == "field":
            frames = field(raw, start, bin_dir)
        else:
            # Reconstruct only from detected sites, leaving all other cells blank.
            sites = set().union(*c["sites"])
            initial = paste(sites)
            require(initial == raw, "incomplete Life specimen")
            frames = life(initial, end - start, bin_dir)
        require([digest(x) for x in frames] == c["source_sha256"][start:], "restoration mismatch")
        restored[name] = frames
    return restored


def translate_glider(frames, bin_dir):
    dx, dy = L["restore_shift"]
    initial = paste(shift(mask(frames[0]), dx, dy, N, N))
    replayed = life(initial, len(frames) - 1, bin_dir)
    require(
        all(
            shift(mask(r), -dx, -dy, N, N) == mask(expected)
            for r, expected in zip(replayed, frames, strict=True)
        ),
        "translated glider mismatch",
    )
    return {
        "shift": [dx, dy],
        "exact_frames": len(replayed),
        "sha256": [digest(r) for r in replayed],
    }


def isolate(raw, center, radius):
    y, x = divmod(center, W)
    sites = sorted(
        {
            (y + j) % H * W + (x + i) % W
            for i in range(-radius, radius + 1)
            for j in range(-radius, radius + 1)
        }
    )
    cells = [CELL.pack(1, 0)] * (W * H)
    for i in sites:
        cells[i] = raw[36 + 8 * i : 44 + 8 * i]
    return sites, raw[:36] + b"".join(cells)


def persistence(trace):
    if trace[0] < F["absolute_v"]:
        return {
            "initial": "absent",
            "first_loss": None,
            "at_assay": trace[F["assay"] - F["capture"]] >= F["absolute_v"],
        }
    return {
        "initial": "present",
        "first_loss": next(
            (F["capture"] + i for i, v in enumerate(trace) if v < F["absolute_v"]), None
        ),
        "at_assay": trace[F["assay"] - F["capture"]] >= F["absolute_v"],
    }


def transplants(intact, peak, bin_dir, *, playback=None):
    control = random.Random(F["random_seed"]).choice([i for i in range(W * H) if i != peak])
    trials = []
    for label, center in (("peak", peak), ("random", control)):
        expected = [values(r)[center] for r in intact]
        for radius in F["halos"]:
            sites, extract = isolate(intact[0], center, radius)
            frames = field(extract, F["capture"], bin_dir)
            if playback is not None:
                playback.append([r.hex() for r in frames])
            actual = [values(r)[center] for r in frames]
            trials.append(
                {
                    "selector": label,
                    "center": center,
                    "halo": radius,
                    "sites": sites,
                    "extract": extract.hex(),
                    "sha256": [digest(r) for r in frames],
                    "intact_v": expected,
                    "observed_v": actual,
                    "intact": persistence(expected),
                    "observed": persistence(actual),
                    "world_exact": frames == intact,
                    "outcome": "exact"
                    if frames == intact
                    else "lost at assay"
                    if persistence(expected)["at_assay"] and not persistence(actual)["at_assay"]
                    else "different trajectory",
                    "center_exact": actual == expected,
                    "max_error": max(abs(a - b) for a, b in zip(actual, expected, strict=True)),
                }
            )
    return trials


def summarize(claims, restored, trials, moved):
    results = {}
    for name, c in claims.items():
        nodes = [n for f in c["history"] for n in f["nodes"]]
        stats = {
            "detections": len(nodes),
            "splits": sum(n["outgoing"] == "split" for n in nodes),
            "merges": sum(n["incoming"] == "merge" for n in nodes),
            "gaps": [f["time"] for f in c["history"] if f["gap"]],
        }
        if "score" in c:
            first = {i for n in c["history"][0]["nodes"] for i in n["sites"]}
            stats["first_disjoint_mask"] = next(
                (
                    f["time"]
                    for f in c["history"]
                    if f["nodes"] and all(first.isdisjoint(n["sites"]) for n in f["nodes"])
                ),
                None,
            )
            stats["held_out"] = {k: v for k, v in c["score"].items() if k != "frames"}
        results[name] = stats
    return {
        "schema": CFG["schema"],
        "detectors": results,
        "exact_frames": {k: len(v) for k, v in restored.items()},
        "translated_glider_exact": moved["exact_frames"],
        "field": [
            {
                k: v
                for k, v in t.items()
                if k not in ("sites", "extract", "sha256", "intact_v", "observed_v")
            }
            for t in trials
        ],
    }


def study(bin_dir, bundle=None):
    runs = sources(bin_dir)
    claims = analyze_life(runs)
    claims.update(analyze_field(runs["field"]))
    expected = preserve(runs, claims)
    if bundle is None:
        bundle = json.loads(encode(expected))
    require(encode(bundle) == encode(expected), "invalid specimen or source")
    restored = restore(bundle, bin_dir)
    moved = translate_glider(restored["glider"], bin_dir)
    trials = transplants(restored["field"], bundle["cards"]["field"]["sites"][0][0], bin_dir)
    data = {
        "recordings": {k: [x.hex() for x in v] for k, v in runs.items()},
        "claims": claims,
        "specimens": bundle,
        "translated": moved,
        "transplants": trials,
    }
    report = summarize(claims, restored, trials, moved)
    report["digests"] = {k: digest(encode(v).encode()) for k, v in data.items()}
    return dict(data, report=report)


def load(path):
    require(path.stat().st_size <= 4_000_000, "oversized artifact")

    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate key")
        return dict(pairs)

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def run(root, bin_dir):
    require(not root.exists(), "destination exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        directory = Path(tmp) / "study"
        directory.mkdir()
        data = study(bin_dir)
        for k, v in data.items():
            (directory / f"{k}.json").write_text(json.dumps(v, indent=2, sort_keys=True) + "\n")
        directory.rename(root)
    return data["report"]


def verify(root, output=None):
    expected = study(None, load(root / "specimens.json"))
    for k, v in expected.items():
        require(encode(load(root / f"{k}.json")) == encode(v), f"invalid {k} evidence")
    if output is not None:
        template = Path(__file__).with_name("inspector.html").read_text()
        payload = encode({key: expected[key] for key in ("claims", "transplants")})
        with output.open("x") as stream:
            stream.write(template.replace("__DATA__", payload.replace("<", r"\u003c")))
    return expected["report"]
