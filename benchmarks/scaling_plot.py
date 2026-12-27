"""Write the S01 local time courses as an accessible SVG from the public receipt."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
series = json.loads((ROOT / "benchmarks/receipts/scaling-s01.json").read_bytes())["summary"][
    "curves"
]
svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 425" role="img" aria-labelledby="title desc">',
    '<title id="title">Local chemistry across five observation times</title>',
    '<desc id="desc">The largest grids approach level two by tick 96. Their mean cumulative number of novel types rises from 102 to 291 between ticks 96 and 384.</desc>',
    '<rect width="1000" height="425" fill="#f7f8fa"/>',
    '<g font-family="system-ui,sans-serif" fill="#203344" font-size="15">',
]


def label(x, y, value, size=15, weight=400, anchor="middle"):
    svg.append(
        f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{value}</text>'
    )


label(32, 40, "S01   /   Local spatial chemistry", 24, 700, "start")
colors = {4: "#9e5100", 8: "#007769", 16: "#3e54bb"}
for i, (side, color) in enumerate(colors.items()):
    x = 644 + 110 * i
    svg.append(f'<circle cx="{x}" cy="33" r="6" fill="{color}"/>')
    label(x + 14, 39, f"{side} × {side}", 16, 600, "start")
for x0, key, title, ticks in [
    (74, "depth", "Maximum confirmed level", [0, 0.5, 1, 1.5, 2]),
    (564, "novelty", "Persistent novel types", [0, 75, 150, 225, 300]),
]:
    label(x0, 91, title, 19, 600, "start")
    for i, v in enumerate(ticks):
        y = 334 - 54 * i
        label(x0 - 14, y + 5, v, 14, 400, "end")
        svg.append(f'<path d="M{x0} {y}h390" stroke="#c6d1dc"/>')
    for side, color in colors.items():
        rows = [r for r in series if r["side"] == side and r["mode"] == "local"]
        pts = [
            (x0 + i * 97.5, round(334 - r[key] * 216 / ticks[-1], 2)) for i, r in enumerate(rows)
        ]
        coords = " ".join(f"{x},{y}" for x, y in pts)
        svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="3"/>')
        for (x, y), row in zip(pts, rows, strict=True):
            if side == 4:
                label(x, 362, row["tick"])
            svg.append(
                f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"><title>{row[key]:.3f}</title></circle>'
            )
label(500, 402, "Tick (doubling intervals)    ·    Means across 32 seeds per grid size")
svg.append("</g></svg>")
(ROOT / "docs/scaling-s01.svg").write_text("\n".join(svg) + "\n")
