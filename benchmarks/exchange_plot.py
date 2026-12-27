"""Render the S04 history with the most confirmed level-three types."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmarks.exchange import identity, verify
from benchmarks.exchange_trace import trace
from runtime.plan import require


def render(row):
    frames = []
    trace(row, frames)
    types = list(dict.fromkeys(name for live in frames for name in live))
    require(len(types) == 9 and all(len(live) <= 1 for live in frames), "unexpected example")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="464" viewBox="0 0 960 464" role="img" aria-labelledby="title desc">',
        '<title id="title">Nine level-three types, one at a time</title>',
        '<desc id="desc">Bars show every census with a live chain of a confirmed level-three type. None overlap.</desc>',
        '<rect width="960" height="464" rx="10" fill="#f6f8fa"/>',
        '<g font-family="system-ui,sans-serif" fill="#162e44" font-size="14">',
    ]

    def label(x, y, text, size=14, weight=400, anchor="start"):
        svg.append(
            f'<text x="{x}" y="{y}" font-weight="{weight}" font-size="{size}" text-anchor="{anchor}">{text}</text>'
        )

    label(24, 36, "Nine level-three types, one at a time", 23, 700)
    label(
        24,
        63,
        "Seed 4127 · Size-selective exchange · Bars show live molecules after their type qualifies.",
    )
    label(24, 101, "Type", 14, 600)
    label(80, 101, "Atoms", 14, 600)
    label(850, 101, "Ticks alive", 14, 600)
    x0 = 154
    for t in range(0, 385, 48):
        x = x0 + t * 1.75
        label(x, 101, str(t), 13, 500, "middle")
        svg.append(f'<path d="M{x} 110v297" stroke="#d5dde5"/>')
    for i, name in enumerate(types):
        y = 130 + i * 33
        ticks = [t for t, live in enumerate(frames) if name in live]
        require(ticks == list(range(ticks[0], ticks[-1] + 1)), "discontinuous example")
        label(24, y + 5, f"T{i + 1}", 14, 600)
        label(100, y + 5, len(name), 14, 400, "middle")
        label(850, y + 5, str(ticks[0]) if len(ticks) == 1 else f"{ticks[0]}–{ticks[-1]}")
        color = "#1c5898" if i == 0 else "#00776c"
        svg.append(
            f'<rect x="{x0 + ticks[0] * 1.75}" y="{y - 9}" width="{len(ticks) * 1.75}" height="18" fill="{color}"/>'
        )
    label(
        24,
        440,
        "T1 formed from two level-two types. T2–T9 inherited level three from an existing precursor.",
        14,
        500,
    )
    svg.append("</g></svg>")
    return "\n".join(svg) + "\n"


if __name__ == "__main__":
    path = ROOT / "benchmarks/receipts/exchange-s04.json"
    verify(path)
    data = json.loads(path.read_bytes())
    require(all(data[k] == v for k, v in identity().items()), "source mismatch")
    row = max(data["rows"], key=lambda r: r["level_three_types"])
    require(row["key"] == [4127, "P"], "example changed")
    (ROOT / "docs/exchange-s04.svg").write_text(render(row))
