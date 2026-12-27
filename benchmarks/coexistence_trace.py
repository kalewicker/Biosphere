"""Post-run reconstruction of the shared S05 overlap using only chamber A."""

import json
import sys
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.coexistence import identity, verify
from benchmarks.coexistence_analysis import intervals
from engines.chemistry import exchange, parallel
from engines.chemistry.compartments import tile
from runtime.plan import digest, require


def trace(row):
    seed, arm = row["key"]
    require(arm == "LI", "expected low isolated arm")
    head = None
    births = {}
    confirmed = {}
    active = {}
    overlaps = []
    contacts = []
    series = []
    records = {}
    reference = islice(exchange.layers(seed, "E"), parallel.END + 1)
    for (t, layer), (tick, solo) in zip(parallel.layers(seed, arm), reference, strict=True):
        head = digest([head, t, layer])
        require(t == tick and layer["chambers"][0] == solo["events"], "chamber divergence")
        candidates = {}
        current = {}
        pre = {}
        for e in solo["events"]:
            op = e["key"][1]
            if op in ("exchange", "shuffle"):
                continue
            for src in e["reads"]:
                if src["entity"] in active:
                    pre[src["entity"]] = src["site"]
            for entity in e["deaths"]:
                if entity in active:
                    records[entity]["end"] = [t, op]
            for w in e["writes"]:
                cell = w["after"]
                entity = cell["entity"]
                if not entity:
                    continue
                if entity in e["births"]:
                    parents = [births[k][0] for k in e["deaths"]] if op == "bond" else []
                    ranks = [confirmed[p] for p in set(parents) if p in confirmed]
                    top = max(ranks, default=0)
                    rank = top + int(ranks.count(top) >= 2)
                    births[entity] = ("".join(a[0] for a in cell["atoms"]), t, rank, parents)
                name, born, rank, _ = births[entity]
                current[entity] = cell["site"]
                if born + 2 == t and name not in confirmed:
                    candidates[name] = min(rank, candidates.get(name, rank))
        if len({births[k][0] for k in pre}) > 1:
            require(len(pre) == 2, "unexpected multiplicity")
            a, b = pre
            x, y = births[a][0], births[b][0]
            contacts.append(
                {
                    "tick": t,
                    "sites": list(pre.values()),
                    "same_tile": tile(pre[a]) == tile(pre[b]),
                    "compatible": [x[-1] != y[0], y[-1] != x[0]],
                }
            )
        confirmed.update(candidates)
        active = {k: site for k, site in current.items() if confirmed.get(births[k][0]) == 3}
        for k in active:
            name, born, rank, parents = births[k]
            if k not in records:
                records[k] = {
                    "name": name,
                    "start": t,
                    "born": born,
                    "rank": rank,
                    "parents": parents,
                }
        if len({births[k][0] for k in active}) > 1 and t < parallel.END:
            overlaps.append(t)
        series.append(active)
    require(
        head == row["head"]
        and intervals(overlaps) == row["intervals"] == row["local"]["intervals"],
        "overlap mismatch",
    )
    require([c["tick"] - 1 for c in contacts] == overlaps, "missing contact")
    return records, series, contacts


def timeline(records, series):
    """Render confirmed occupancy, including a later copy of a frozen type."""
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="416" viewBox="0 0 960 416" role="img" aria-labelledby="title desc">',
        '<title id="title">Two level-three types overlap for 21 clocks</title>',
        '<desc id="desc">Seed 5106, chamber A. Green shading marks overlap on ticks 64–71, 75 and 78–89. The bridge opens after tick 96 in the delayed arm.</desc>',
        '<rect width="960" height="416" rx="10" fill="#f6f8fa"/>',
        '<g font-family="system-ui,sans-serif" fill="#162e44" font-size="14">',
    ]

    def label(x, y, text, size=14, weight=400, anchor="start"):
        svg.append(
            f'<text x="{x}" y="{y}" font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{text}</text>'
        )

    def x(t):
        return 162 + (t - 40) * 5.5

    label(24, 36, "Two level-three types coexist for 21 clocks", 23, 700)
    label(
        24, 63, "Seed 5106 · Isolated chamber A · Each bar tracks one molecule of a confirmed type."
    )
    label(24, 101, "Chain", 14, 600)
    label(845, 101, "Ticks", 14, 600)
    for t in range(40, 161, 20):
        label(x(t), 101, str(t), 13, 500, "middle")
        svg.append(f'<path d="M{x(t)} 110v207" stroke="#d5dde5"/>')
    for a, b in intervals([t for t, active in enumerate(series) if len(active) > 1]):
        svg.append(
            f'<rect x="{x(a)}" y="110" width="{5.5 * (b - a + 1)}" height="207" fill="#b5e5cc"/>'
        )
    for i, (key, record) in enumerate(records.items()):
        y = 130 + 34 * i
        ticks = [t for t, active in enumerate(series) if key in active]
        require(
            ticks == list(range(ticks[0], ticks[-1] + 1)) and 40 <= ticks[0] <= ticks[-1] < 160,
            "unexpected span",
        )
        name = str(len(record["name"])) + " atoms" + (" · copy" if record["rank"] < 3 else "")
        label(24, y + 5, name, 14, 600)
        label(845, y + 5, str(ticks[0]) if len(ticks) == 1 else f"{ticks[0]}–{ticks[-1]}")
        svg.append(
            f'<rect x="{x(ticks[0])}" y="{y - 9}" width="{len(ticks) * 5.5}" height="18" fill="#1c5898"/>'
        )
    svg.append(
        f'<path d="M{x(97)} 110v207" stroke="#ad4900" stroke-width="2" stroke-dasharray="5 4"/>'
    )
    label(
        24,
        353,
        "Green bands mark overlap. The dashed line marks the first connected tick in the delayed arm.",
        14,
        500,
    )
    label(
        24,
        382,
        "Both arms share this history through tick 96. Only the isolated arm is shown thereafter.",
    )
    svg.append("</g></svg>")
    return "\n".join(svg) + "\n"


if __name__ == "__main__":
    path = ROOT / "benchmarks/receipts/coexistence-s05.json"
    verify(path)
    data = json.loads(path.read_bytes())
    require(all(data[k] == v for k, v in identity().items()), "source mismatch")
    row = next(r for r in data["rows"] if r["key"] == [5106, "LI"])
    records, series, contacts = trace(row)
    print(json.dumps({"records": records, "contacts": contacts}))
    (ROOT / "docs/coexistence-s05.svg").write_text(timeline(records, series))
