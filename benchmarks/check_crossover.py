"""Audit a complete crossover receipt without a GPU or Qt installation."""

import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from neuro_crossover import LIMITS, ROOT, digest, recipes, require


def audit(data):
    source = ROOT / "examples/neuro-lif.json"
    for file in (
        source,
        ROOT / "runtime/neuro_window.py",
        ROOT / "benchmarks/neuro_crossover.py",
    ):
        require(data["sha256"][file.name] == digest(file.read_bytes()), file.name)
    for key in ("probe", "end_probe"):
        probe = data[key]
        for field in ("device", "os", "math", "library_sha256", "low_power_mode"):
            require(probe[field] == data["probe"][field], field)
        require(
            not probe["fallback"]
            and probe["library_sha256"] == data["sha256"]["point.metallib"],
            key,
        )
    require(
        "missing Metal kernel point_gather_v1" in data["missing_kernel"],
        "negative control",
    )
    require(data["limits"] == LIMITS, "limits")
    cases = dict(recipes(source.read_bytes()))
    require(len(cases) == 18 and cases.keys() == data["cases"].keys(), "case list")
    modes = ["cpu", "cpu-plot", "m8", "m8-plot", "m128", "m128-plot"]
    for name, doc in cases.items():
        c = data["cases"][name]
        require(
            digest(json.dumps(doc, sort_keys=True).encode()) == c["recipe_sha256"], name
        )
        require(
            c["cells"] == doc["population"]["count"]
            and c["contacts"] == len(doc["contacts"])
            and c["sources"] == len(doc["pulses"]),
            name,
        )
        sources = {x["target"][2] for x in doc["pulses"]}
        require(
            c["arrivals"] == sum(e["from"][2] in sources for e in doc["contacts"]), name
        )
        for k, bound in LIMITS.items():
            require(0 <= c["errors"][k] <= bound, k)
        require(c["placement"]["0"]["backend"] == "cpu", "cpu")
        for chunk in (8, 128):
            p = c["placement"][str(chunk)]
            require(
                p["backend"] == "metal"
                and not p["fallback"]
                and p["device"] == probe["device"]
                and p["library_sha256"] == probe["library_sha256"],
                "device",
            )
            require(
                p["reserved"] == p["consumed"] == c["arrivals"], "delivery accounting"
            )
            require(
                p["dispatches"] == 192 * (2 if c["contacts"] else 1)
                and p["command_buffers"] == math.ceil(192 / chunk) + 1
                and p["sample_tile_bytes"] == chunk * 24,
                "submission accounting",
            )
        rows = c["rows"]
        require(len(rows) == 78, "denominator")
        for i, r in enumerate(rows):
            trial, pos = divmod(i, 6)
            require(
                r["round"] == trial
                and r["mode"] == modes[(pos + max(0, trial - 1)) % 6],
                "order",
            )
            require(
                math.isfinite(r["wall_ms"]) and r["wall_ms"] >= r["cli_ms"] > 0, "wall"
            )
            for key in ("gpu_ms", "batch_ms", "render_ms"):
                present = (
                    r["mode"].endswith("-plot")
                    if key == "render_ms"
                    else r["mode"].startswith("m")
                )
                require(0 < r[key] <= r["wall_ms"] if present else r[key] is None, key)
        for mode in modes:
            group = [r for r in rows if r["mode"] == mode and r["round"]]
            for key in ("wall_ms", "cli_ms", "gpu_ms", "batch_ms", "render_ms"):
                v = sorted(r[key] for r in group if r[key] is not None)
                if v:
                    require(
                        len(v) == 12
                        and [round(t, 4) for t in (v[0], (v[5] + v[6]) / 2, v[-1])]
                        == c["summary"][mode][key],
                        key,
                    )


def bracket(data, follow):
    for name, h in follow["sha256"].items():
        expected = data["sha256"].get(name)
        if name == "neuro_bracket.py":
            expected = digest(Path(__file__).with_name(name).read_bytes())
        require(h == expected, name)
    for probe in (follow["probe"], follow["end_probe"]):
        for k in (
            "device",
            "library_sha256",
            "os",
            "low_power_mode",
            "math",
            "fallback",
        ):
            require(probe[k] == data["probe"][k], k)
    require(follow["limits"] == LIMITS, "bounds")
    require(
        set(follow["cases"])
        == {"257", "8192", "12288", "16384", "20480", "24576", "32768"},
        "bracket",
    )
    base = next(recipes((ROOT / "examples/neuro-lif.json").read_bytes()))[1]
    for n, c in follow["cases"].items():
        ticks = 1 if n == "257" else 192
        doc = dict(
            base,
            population=dict(base["population"], count=int(n)),
            until_us=ticks * 125,
        )
        require(
            c["recipe_sha256"] == digest(json.dumps(doc, sort_keys=True).encode()), n
        )
        require(c["ticks"] == ticks and len(c["rows"]) == 26, n)
        for k, bound in LIMITS.items():
            require(0 <= c["errors"][k] <= bound, k)
        for i, row in enumerate(c["rows"]):
            trial, j = divmod(i, 2)
            metal = bool(j) != (trial > 0 and trial % 2 == 0)
            require(
                row["mode"] == ("m128" if metal else "cpu") and row["round"] == trial, n
            )
            require(
                math.isfinite(row["wall_ms"]) and row["wall_ms"] >= row["cli_ms"] > 0, n
            )
        for m in ("cpu", "m128"):
            for k in ("wall_ms", "cli_ms", "batch_ms", "gpu_ms"):
                if m == "cpu" and k in ("batch_ms", "gpu_ms"):
                    continue
                values = [r[k] for r in c["rows"] if r["round"] and r["mode"] == m]
                require(
                    [
                        round(t, 4)
                        for t in (min(values), statistics.median(values), max(values))
                    ]
                    == c["summary"][m][k],
                    k,
                )
        print(n, *(c["summary"][m]["wall_ms"] for m in ("cpu", "m128")))


def describe(data):
    for name, c in data["cases"].items():
        s = c["summary"]
        print(
            name,
            *[round(s[m]["wall_ms"][1], 2) for m in s],
            "GPU",
            s["m128"]["gpu_ms"][1],
            "batch",
            s["m128"]["batch_ms"][1],
        )
    for k in LIMITS:
        print(k, max(c["errors"][k] for c in data["cases"].values()))
    draws = [
        r["render_ms"]
        for c in data["cases"].values()
        for r in c["rows"]
        if r["round"] and r["render_ms"] is not None
    ]
    print(
        "Render ms",
        statistics.median(draws),
        sorted(draws)[math.ceil(0.95 * len(draws)) - 1],
    )


if __name__ == "__main__":
    receipt = json.loads(Path(sys.argv[1]).read_bytes())
    audit(receipt)
    describe(receipt)
    if len(sys.argv) == 3:
        bracket(receipt, json.loads(Path(sys.argv[2]).read_bytes()))
