"""Read the V4-062 essential delta as recorded scores, without model execution."""

import hashlib
import io
import json
import math
import struct
import zipfile

from .five_site import objects

PREFIX = "amendment_v4/v4_062/"
ARMS = [
    "intact",
    "frozen",
    "shuffled",
    "blockA",
    "blockB",
    "halfA",
    "halfB",
    "hvaA",
    "hvaB",
    "jointA",
    "jointB",
    "rescueA",
    "rescueB",
    "wrong",
    "wrongBlockA",
    "wrongBlockB",
    "single1",
    "long",
]
MODELS = ["native_gold", "native_E", "native_raw", "D_gold", "D_E", "D_raw"]
PAIRS = [
    ["native_E", "D_E"],
    ["native_gold", "D_gold"],
    ["D_gold", "D_E"],
    ["native_gold", "native_E"],
    ["native_gold", "D_E"],
]
MIXED = {642: [0, 1, 3], 608: [0, 1, 2, 3, 4]}
SPLITS = {"primary": 62101, "replication": 62201}
DRAW = {"cues", "history", "seeds", "target"}
BASE = {
    "score",
    "actual",
    "standard",
    "weights",
    "choice_fraction",
    "active",
    "arms",
    "seeds",
}
EXTRA = {"strata_sum", "strata_count", "checkpoint", "curve", "choices"}
WIDTH = {"<f8": 8, "<f4": 4, "<i2": 2, "<i8": 8, "|i1": 1, "|u1": 1, "<U11": 44}


def check(ok, why):
    if not ok:
        raise ValueError(f"V4-062: {why}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=objects)


def inputs():
    records = {}
    for split in SPLITS:
        for geom, mixed in MIXED.items():
            for h in range(4 if geom == 642 else 5):
                records[f"{split}_{geom}_fixed{h}"] = (split, geom, [h])
            records[f"{split}_{geom}_mixed"] = (split, geom, mixed)
    return records


def inventory():
    names = {
        "NEXT.md",
        "REPORT.md",
        "REPRODUCE.md",
        "compact_essential62.py",
        "fixed_history.png",
        "freeze.json",
        "full_output_hashes.json",
        "mean_scores.csv",
        "mixed_results.json",
        "reference_replay.json",
        "report62.py",
        "run62.py",
        "summary.json",
        "summary.png",
        "manifest_essential.json",
    }
    for split in SPLITS:
        for stage in ("fixed", "mixed"):
            names.add(f"{split}_{stage}_summary.json")
        for geom in MIXED:
            names.update(
                [f"draws_{split}_{geom}.json", f"essential/draws_{split}_{geom}.npz"]
            )
    for tag in inputs():
        names.add(tag + ".json")
        names.update(f"essential/{tag}_{model}.npz" for model in MODELS)
    return names


def members(z, names, limit):
    items = z.infolist()
    check(
        len(items) == len(names) and set(z.namelist()) == names,
        "unexpected, missing or duplicate member",
    )
    check(
        sum(i.file_size for i in items) <= limit
        and all(
            0 < i.file_size <= 4 * 1024 * 1024 and not i.flag_bits & 1 for i in items
        ),
        "member limits",
    )


def payload(raw, spec):
    # Only canonical NPY 1.0, C order, fixed numeric or fixed Unicode fields.
    check(raw.startswith(b"\x93NUMPY\x01\x00"), "NPY version")
    end = 10 + int.from_bytes(raw[8:10], "little")
    shape = spec["shape"]
    dtype = spec["dtype"]
    check(
        dtype in WIDTH
        and 1 <= len(shape) <= 6
        and all(type(d) is int and 0 < d <= 640 for d in shape),
        "array type or shape",
    )
    header = (
        f"{{'descr': '{dtype}', 'fortran_order': False, 'shape': {tuple(shape)}, }}"
    )
    check(end <= 1024 and raw[10:end].rstrip() == header.encode(), "array header")
    buf = raw[end:]
    check(
        len(buf) == math.prod(shape) * WIDTH[dtype] and sha(buf) == spec["sha256"],
        "array payload",
    )
    return buf


def arrays(raw, spec, active, seeds):
    expected = DRAW if not active else BASE | (EXTRA if len(active) > 1 else set())
    derived = set() if not active else {"curve_mean", "intact_curve"}
    check(
        set(spec["retained_exact"]) == expected
        and set(spec["derived_curves"]) == derived,
        "retention contract",
    )
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members(z, {k + ".npy" for k in expected | derived}, 8 * 1024 * 1024)
        fields = spec["fields"]
        data = {k: payload(z.read(k + ".npy"), fields[k]) for k in expected}
    check(data["seeds"] == struct.pack("<96q", *seeds), "seed axis")
    if active:
        check(
            data["arms"]
            == b"".join(a.ljust(11, "\0").encode("utf-32le") for a in ARMS),
            "arm axis",
        )
        check(
            data["active"] == struct.pack(f"<{len(active)}q", *active) * 18,
            "history axis",
        )
        for key, shape in (
            ("score", [18, 96, 2, 2]),
            ("standard", [18, 96, 2, len(active), 2]),
        ):
            check(
                fields[key]["shape"] == shape and fields[key]["dtype"] == "<f8",
                "score axes",
            )
    return data


def means(raw, n):
    # arm, seed, phase, optional history, cue
    values = struct.unpack(f"<{18 * 96 * 4 * n}d", raw)
    check(all(0 <= v <= 1 for v in values), "probability range")
    stride = 4 * n

    def average(arm, phase, history, cue):
        start = arm * 96 * stride + (phase * n + history) * 2 + cue
        return math.fsum(values[start : start + 96 * stride : stride]) / 96

    return [
        {
            arm: [[average(i, phase, h, cue) for cue in range(2)] for phase in range(2)]
            for i, arm in enumerate(ARMS)
        }
        for h in range(n)
    ]


def near(x, y):
    check(abs(x - y) <= 1e-12, "score disagreement")


def difference(a, b):
    absolute = contrast = 0
    for arm in ARMS:
        for phase in range(2):
            for cue in range(2):
                delta = b[arm][phase][cue] - a[arm][phase][cue]
                control = b["intact"][phase][cue] - a["intact"][phase][cue]
                absolute = max(absolute, abs(delta))
                contrast = max(contrast, abs(delta - control))
    return absolute, contrast


def verify_record(record, results, active, worst):
    for i, h in enumerate([None, *active]):
        kind = "pooled" if i == 0 else "standard"
        for model, views in results.items():
            metrics = record["metrics"][model]
            if i:
                block = metrics[kind][i - 1]
                check(block["family"] == h, "probe family")
                gates = block["gates"]
            else:
                gates = metrics[kind]
            for cue in (0, 1):
                check(gates[cue]["cue"] == cue, "cue axis")
                for arm in ARMS:
                    for phase in (0, 1):
                        near(views[i][arm][phase][cue], gates[cue]["mean"][arm][phase])
        for a, b in PAIRS:
            key = f"{a}_vs_{b}"
            eq = record["equivalence"][key][kind]
            if i:
                check(eq[i - 1]["family"] == h, "comparison family")
                eq = eq[i - 1]["equivalence"]
            for metric, value in zip(
                ("abs", "contrast"),
                difference(results[a][i], results[b][i]),
                strict=True,
            ):
                near(value, eq["max_" + metric])
                label = f"max_{kind}_{metric}"
                worst[key][label] = max(value, worst[key].get(label, 0))


def tables(report, scores, worst):
    """Check the rounded rows of the supplied report against the unrounded arrays."""
    rows = {}
    for pair, values in worst.items():
        rows[(pair,)] = [
            f"{100 * max(values['max_pooled_' + k], values['max_standard_' + k]):.3f} pp"
            for k in ("abs", "contrast")
        ] + ["5 pp"]
    for split in SPLITS:
        for geom in MIXED:
            mixed = scores[f"{split}_{geom}_mixed"]
            for model in ("native_gold", "native_E", "D_gold", "D_E"):
                a = mixed[model]
                values = [sum(x) / 2 for x in a["intact"]]
                for left, right in (
                    ("blockA", "blockB"),
                    ("halfA", "halfB"),
                    ("blockB", "blockA"),
                    ("rescueA", "rescueB"),
                ):
                    values.append((a[left][1][0] + a[right][1][1]) / 2)
                rows[(f"{split} / j{geom}", model)] = [
                    f"{100 * v:.2f}%" for v in values
                ]
        for geom, delay, index in ((642, 35, 1), (642, 60, 2), (608, 45, 1)):
            fixed = scores[f"{split}_{geom}_fixed{index}"]
            rows[(f"j{geom} same{delay} / {split}",)] = [
                f"{50 * sum(fixed[m]['intact'][1]):.2f}%"
                for m in ("native_raw", "D_raw", "native_E", "D_E")
            ]
    seen = set()
    for line in report.decode("utf8").splitlines():
        cells = tuple(x.strip() for x in line.split("|")[1:-1])
        for size in (1, 2):
            key = cells[:size]
            if key in rows:
                check(
                    key not in seen and list(cells[size:]) == rows[key],
                    "report table mismatch",
                )
                seen.add(key)
                break
    check(seen == rows.keys(), "missing report rows")
    return len(seen)


def evaluate(files):
    freeze = decode(files["freeze.json"])
    check(freeze["driver_sha"] == sha(files["run62.py"]), "driver digest")
    check(
        freeze["arms"] == ARMS
        and freeze["comparisons"] == PAIRS
        and freeze["T"] == 320
        and freeze["late"] == 80
        and freeze["levels"] == 17,
        "design",
    )
    check(
        freeze["gates"]["observer_max_difference"]
        == freeze["gates"]["observer_max_contrast_difference"]
        == 0.05,
        "limits",
    )
    check(
        [b["geometry"] for b in freeze["native"]] == list(MIXED), "geometry inventory"
    )
    for native, candidate in zip(freeze["native"], freeze["candidate"], strict=True):
        check(
            all(
                native[k] == candidate[k]
                for k in ("geometry", "families", "temp", "source_sha", "indices")
            ),
            "source or calibration mismatch",
        )
    hashes = decode(files["full_output_hashes.json"])["files"]
    check(
        set(hashes)
        == {k.removeprefix("essential/") for k in files if k.startswith("essential/")},
        "array index",
    )
    for split, first in SPLITS.items():
        seeds = freeze["seeds"][split]
        check(seeds == list(range(first, first + 96)), "seed bank")
        for geom in MIXED:
            name = f"draws_{split}_{geom}.npz"
            arrays(files["essential/" + name], hashes[name], [], seeds)
    worst = {f"{a}_vs_{b}": {} for a, b in PAIRS}
    scores = {}
    for tag, (split, geom, active) in inputs().items():
        rec = decode(files[tag + ".json"])
        check(
            rec["tag"] == tag
            and rec["geometry"] == geom
            and rec["split"] == split
            and rec["active"] == active,
            "record identity",
        )
        views = {}
        for model in MODELS:
            name = f"{tag}_{model}.npz"
            data = arrays(
                files["essential/" + name], hashes[name], active, freeze["seeds"][split]
            )
            views[model] = means(data["score"], 1) + means(
                data["standard"], len(active)
            )
        verify_record(rec, views, active, worst)
        scores[tag] = {model: matrices[0] for model, matrices in views.items()}
    summary = decode(files["summary.json"])
    for pair, metrics in worst.items():
        for key, value in metrics.items():
            near(value, summary["overall"][pair][key])
    count = len(scores) * len(MODELS) * len(ARMS) * 96 * 640
    check(count == summary["decision_episodes"], "decision count")
    return {
        "mode": "v4_062_recorded_learning_scores.v1",
        "report_rows_checked": tables(files["REPORT.md"], scores, worst),
        "seed_ranges": {split: [first, first + 95] for split, first in SPLITS.items()},
        "rule_seed_policy_text": freeze["rule"]["seed_policy"],
        "states": freeze["states"],
        "source_and_lookup_ids": {
            kind: [
                {k: b[k] for k in ("geometry", "source_sha", "lookup_sha", "families")}
                for b in freeze[kind]
            ]
            for kind in ("native", "candidate")
        },
        "physical_integration": False,
        "learner_rerun": False,
        "fresh_decisions_represented": count,
        "dependencies_verified": False,
        "observer_limits_met": all(max(v.values()) <= 0.05 for v in worst.values()),
        "differences": worst,
        "axes": ["arm", "phase_acquisition_reversal", "cue"],
        "pooled_means": scores,
    }


def inspect(archive, report, archive_sha256, freeze_sha256):
    with archive.open("rb") as stream:
        raw = stream.read(32 * 1024 * 1024 + 1)
    check(len(raw) <= 32 * 1024 * 1024 and sha(raw) == archive_sha256, "archive pin")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = inventory()
            members(z, {PREFIX + n for n in names}, 32 * 1024 * 1024)
            manifest = decode(z.read(PREFIX + "manifest_essential.json"))
            check(
                set(manifest)
                == {"v4_062/" + n for n in names - {"manifest_essential.json"}},
                "manifest inventory",
            )
            files = {}
            for name in sorted(names - {"manifest_essential.json"}):
                data = z.read(PREFIX + name)
                check(
                    manifest["v4_062/" + name]
                    == {"bytes": len(data), "sha256": sha(data)},
                    "member digest",
                )
                files[name] = data
        check(sha(files["freeze.json"]) == freeze_sha256, "freeze pin")
        with report.open("rb") as stream:
            check(
                stream.read(len(files["REPORT.md"]) + 1) == files["REPORT.md"],
                "external report mismatch",
            )
        result = evaluate(files)
    except (
        zipfile.BadZipFile,
        struct.error,
        RecursionError,
        NotImplementedError,
    ) as exc:
        raise ValueError("V4-062: invalid archive") from exc
    return dict(
        result,
        archive_sha256=archive_sha256,
        freeze_sha256=freeze_sha256,
        report_sha256=sha(files["REPORT.md"]),
    )
