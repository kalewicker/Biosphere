"""Self-contained, script-free inspection of exact E08 regulation reports."""

from html import escape

COLORS = {"exposed": "#006856", "reset": "#9e3918", "exposed_open": "#596597"}
NAMES = {
    "exposed": "Primed",
    "reset": "Memory reset",
    "exposed_open": "Primed · open loop",
    "unexposed": "Sham history",
    "unexposed_open": "Sham history · open loop",
    "native": "E08 threshold",
    "native_open": "E08 threshold · open loop",
    "constant": "Constant",
}


def chart(trials, band):
    series = {
        key: [max(abs(a["error"]) for a in row["agents"]) for row in trials[key]["rows"]]
        for key in COLORS
    }
    ceiling = int(max(max(s) for s in series.values())) + 1
    n = len(series["exposed"])

    def x(t):
        return 55 + (t - 1) * 805 / (n - 1)

    def y(v):
        return 214 - 190 * float(v) / ceiling

    out = [
        '<svg viewBox="0 0 900 252" role="img" aria-label="Maximum absolute store error across agents by tick">',
        f'<rect x="55" y="{y(band)}" width="805" height="{214 - y(band)}" fill="#bfe9d5"/>',
    ]
    for level in (0, ceiling / 2, ceiling):
        out.append(
            f'<path d="M55 {y(level)}h805" stroke="#cbd4d4"/><text x="44" y="{y(level) + 5}" text-anchor="end">{level:g}</text>'
        )
    for row in trials["exposed"]["rows"]:
        t = row["tick"]
        if row["requested_per_agent"]:
            out.append(
                f'<rect x="{x(t) - 10}" width="20" y="24" height="190" fill="#c17b16" opacity=".14"/>'
            )
        if row["ledger"]["shock"]:
            out.append(f'<path d="M{x(t)} 24V214" stroke="#4d5050" stroke-dasharray="4 5"/>')
        if t == 1 or t % 3 == 0:
            out.append(f'<text x="{x(t)}" y="236" text-anchor="middle">{t}</text>')
    for key in reversed(COLORS):
        points = " ".join(f"{x(t):.2f},{y(v):.2f}" for t, v in enumerate(series[key], 1))
        color = COLORS[key]
        out.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.7" points="{points}"/>')
        for t, v in enumerate(series[key], 1):
            out.append(
                f'<circle cx="{x(t)}" cy="{y(v)}" r="3.6" fill="{color}"><title>{NAMES[key]} · tick {t} · {float(v):.4f}</title></circle>'
            )
    return "".join(out) + "</svg>"


def render(report):
    plan = report["plan"]
    hold = plan["config"]["hold"]
    out = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Biosphere · Store regulation</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;background:#f3f5f2;color:#182f32;margin:4vw auto;padding:0 18px;max-width:960px}
h1{font-size:clamp(29px,5vw,44px);margin:6px 0;letter-spacing:-.04em}
details{margin:18px 0;padding:18px;background:white;border:1px solid #d1dcd7;border-radius:10px}
summary{font-size:21px;font-weight:650;cursor:pointer;overflow-wrap:anywhere}
svg{width:100%;font:14px system-ui;fill:#385256}
div{overflow:auto}table{font-size:14px;width:100%;text-align:right;font-variant-numeric:tabular-nums;border-collapse:collapse}
td,th{border-bottom:1px solid #dfe6e3;padding:8px;white-space:nowrap}
td:first-child,th:first-child{text-align:left}small{color:#405958;overflow-wrap:anywhere}
span{font-weight:600;display:inline-block;margin-right:20px}
</style><body><b>BIOSPHERE &nbsp; / &nbsp; E08</b><h1>Store regulation under pressure</h1>""",
        f"<p>Each chart shows the larger absolute error of two agents at each tick. Recovery requires both stores inside the green band (±0.5) for at least the final {hold} post-pressure ticks of the episode window. Gold marks requested disturbances. The dashed line marks the shared field shock.</p>",
        "<p>Tables sum absolute errors and count out-of-band observations over both agents. Intake is transferred resource. Clipped doses invalidate the corresponding comparisons.</p>",
    ]
    for label, trials in report["runs"].items():
        out.append(
            f"<details {'open' if label != 'sham' else ''}><summary>{escape(label)}</summary><p>"
        )
        out.extend(
            f'<span style="color:{color}">● {NAMES[k]}</span>' for k, color in COLORS.items()
        )
        out.extend(
            [
                "</p>",
                chart(trials, plan["band"]),
                "<div><table><tr><th>Controller</th><th>Total error</th><th>Outside / 48</th><th>Intake</th><th>Episodes</th></tr>",
            ]
        )
        for key, display_name in NAMES.items():
            m = trials[key]["metrics"]
            status = " · ".join(e["status"].replace("_", " ") for e in m["episodes"]) or "—"
            if not m["dose_complete"]:
                status = "Clipped dose"
            out.append(
                f"<tr><td>{display_name}</td><td>{float(m['absolute_error']):.2f}</td><td>{m['outside_agent_ticks']}</td><td>{float(m['transferred']):.2f}</td><td>{status}</td></tr>"
            )
        out.append("</table></div></details>")
    out.append(
        f"<small>Deterministic diagnostic · report SHA-256 {report['sha256']}</small></body></html>"
    )
    return "".join(out)
