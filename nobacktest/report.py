"""Turn the ledger into a leaderboard, a chart and a static page."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

from . import ledger
from .account import Rules
from .engine import DECISIONS, EQUITY, load_config, load_state

START, END = "<!-- LEADERBOARD:START -->", "<!-- LEADERBOARD:END -->"
COLORS = ["#4f8cff", "#27d796", "#ff5d6c", "#f5a524", "#a78bfa", "#22d3ee",
          "#f472b6", "#94a3b8", "#84cc16", "#fb923c", "#e879f9", "#facc15"]
GROUPS = {"llm": "AI model", "rule": "Rule", "benchmark": "Benchmark"}


def _ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def build(root: Path) -> dict:
    cfg = load_config(root)
    rules = Rules(**cfg.get("rules", {}))
    state = load_state(root)
    series: dict[str, list] = {}
    for row in ledger.read(root / EQUITY):
        series.setdefault(row["agent"], []).append((_ts(row["ts"]), row["equity"]))
    errors: dict[str, int] = {}
    last_reason: dict[str, str] = {}
    for row in ledger.read(root / DECISIONS):
        if row.get("error"):
            errors[row["agent"]] = errors.get(row["agent"], 0) + 1
        elif row.get("reason"):
            last_reason[row["agent"]] = row["reason"]

    rows = []
    for spec in cfg["agent"]:
        agent_id = spec["id"]
        acct = state["accounts"].get(agent_id)
        if not acct or agent_id not in series:
            continue
        pts = series[agent_id]
        rows.append(
            {
                "id": agent_id,
                "label": spec.get("label", agent_id),
                "group": spec.get("group", "rule"),
                "model": spec.get("model"),
                "equity": round(acct["equity"], 2),
                "return_pct": round((acct["equity"] / rules.start_equity - 1) * 100, 2),
                "max_drawdown_pct": round(acct["max_drawdown"] * 100, 2),
                "trades": acct["trades"],
                "fees": round(acct["fees"], 2),
                "funding": round(acct["funding"], 2),
                "days_live": round((pts[-1][0] - pts[0][0]) / 86400, 1),
                "errors": errors.get(agent_id, 0),
                "last_reason": last_reason.get(agent_id, ""),
                "points": pts,
            }
        )
    rows.sort(key=lambda r: r["return_pct"], reverse=True)
    all_ts = [p[0] for r in rows for p in r["points"]]
    return {
        "start_equity": rules.start_equity,
        "universe": cfg["universe"],
        "first_tick": min(all_ts) if all_ts else None,
        "last_tick": max(all_ts) if all_ts else None,
        "rows": rows,
    }


def _fmt_day(ts) -> str:
    if not ts:
        return "not started"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d %b %Y %H:%M UTC")


def markdown_table(data: dict) -> str:
    if not data["rows"]:
        return "_The scoreboard has not ticked yet._"
    out = [
        f"Live since **{_fmt_day(data['first_tick'])}**. Last update **{_fmt_day(data['last_tick'])}**. "
        f"Every account started with ${data['start_equity']:,.0f} of paper money.",
        "",
        "| # | Agent | Type | Equity | Return | Max drawdown | Trades | Fees paid | Days live |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(data["rows"], start=1):
        out.append(
            f"| {i} | **{r['label']}** | {GROUPS.get(r['group'], r['group'])} | "
            f"${r['equity']:,.2f} | {r['return_pct']:+.2f}% | {r['max_drawdown_pct']:.2f}% | "
            f"{r['trades']} | ${r['fees']:,.2f} | {r['days_live']} |"
        )
    out += ["", "![Equity curves](docs/equity.svg)"]
    return "\n".join(out)


def svg_chart(data: dict, width: int = 920, height: int = 380) -> str:
    rows = data["rows"]
    pad_l, pad_r, pad_t, pad_b = 56, 220, 20, 34
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    base = data["start_equity"]
    pts_all = [(t, (e / base - 1) * 100) for r in rows for t, e in r["points"]]
    t0 = min((p[0] for p in pts_all), default=0)
    t1 = max((p[0] for p in pts_all), default=1)
    lo = min([p[1] for p in pts_all] + [-0.5])
    hi = max([p[1] for p in pts_all] + [0.5])
    span_t = (t1 - t0) or 1.0
    span_y = (hi - lo) or 1.0

    def x(t):
        return pad_l + (t - t0) / span_t * plot_w

    def y(v):
        return pad_t + (hi - v) / span_y * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui,sans-serif" font-size="12">',
        f'<rect width="{width}" height="{height}" fill="#0d1117"/>',
    ]
    for k in range(5):
        v = lo + span_y * k / 4
        parts.append(f'<line x1="{pad_l}" x2="{pad_l + plot_w}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#21262d"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y(v) + 4:.1f}" fill="#8b949e" text-anchor="end">{v:+.1f}%</text>')
    parts.append(f'<line x1="{pad_l}" x2="{pad_l + plot_w}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#484f58" stroke-dasharray="4 4"/>')
    parts.append(f'<text x="{pad_l}" y="{height - 10}" fill="#8b949e">{_fmt_day(t0)}</text>')
    parts.append(f'<text x="{pad_l + plot_w}" y="{height - 10}" fill="#8b949e" text-anchor="end">{_fmt_day(t1)}</text>')
    for i, r in enumerate(rows):
        color = COLORS[i % len(COLORS)]
        coords = [(x(t), y((e / base - 1) * 100)) for t, e in r["points"]]
        if len(coords) > 1:
            path = " ".join(f"{a:.1f},{b:.1f}" for a, b in coords)
            parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
        cx, cy = coords[-1]
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.5" fill="{color}"/>')
        ly = pad_t + 14 + i * 20
        parts.append(f'<rect x="{pad_l + plot_w + 16}" y="{ly - 9}" width="10" height="10" rx="2" fill="{color}"/>')
        parts.append(
            f'<text x="{pad_l + plot_w + 32}" y="{ly}" fill="#c9d1d9">'
            f'{html.escape(r["label"][:24])} {r["return_pct"]:+.1f}%</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def html_page(data: dict, chart: str, repo: str) -> str:
    body = []
    for i, r in enumerate(data["rows"], start=1):
        cls = "up" if r["return_pct"] >= 0 else "down"
        body.append(
            f"<tr><td>{i}</td><td><b>{html.escape(r['label'])}</b>"
            f"<div class='why'>{html.escape(r['last_reason'])}</div></td>"
            f"<td>{GROUPS.get(r['group'], r['group'])}</td><td>${r['equity']:,.2f}</td>"
            f"<td class='{cls}'>{r['return_pct']:+.2f}%</td><td>{r['max_drawdown_pct']:.2f}%</td>"
            f"<td>{r['trades']}</td><td>${r['fees']:,.2f}</td><td>{r['days_live']}</td></tr>"
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>nobacktest: do AI trading agents make money?</title>
<meta name="description" content="A live, forward only scoreboard for AI trading agents. Every decision is written down before the market moves. No backtests.">
<style>
body{{margin:0;background:#0d1117;color:#c9d1d9;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:980px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-size:34px;margin:0 0 6px;color:#fff}} .sub{{color:#8b949e;margin:0 0 24px}}
table{{width:100%;border-collapse:collapse;margin:20px 0;font-size:14px}}
th,td{{padding:9px 8px;border-bottom:1px solid #21262d;text-align:left;vertical-align:top}}
th{{color:#8b949e;font-weight:600}} .up{{color:#27d796}} .down{{color:#ff5d6c}}
.why{{color:#8b949e;font-size:12px;max-width:340px}} a{{color:#4f8cff}}
.box{{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:16px 18px;margin:20px 0}}
svg{{width:100%;height:auto;border-radius:10px;border:1px solid #21262d}}
</style></head><body><main>
<h1>Do AI trading agents make money?</h1>
<p class="sub">Live results. No backtests. Live since {_fmt_day(data['first_tick'])}. Last update {_fmt_day(data['last_tick'])}.</p>
{chart}
<table><thead><tr><th>#</th><th>Agent</th><th>Type</th><th>Equity</th><th>Return</th><th>Max drawdown</th><th>Trades</th><th>Fees paid</th><th>Days live</th></tr></thead>
<tbody>{''.join(body)}</tbody></table>
<div class="box"><b>How to check this yourself.</b> Every decision is written to a hash chained ledger and committed to git before the next price arrives. Clone the repository and run <code>python -m nobacktest verify</code>.</div>
<p>Paper money only. Nothing here is financial advice. <a href="https://github.com/{repo}">Source and full ledger on GitHub</a>.</p>
</main></body></html>
"""


def write(root: Path, repo: str = "adensvaz/nobacktest") -> dict:
    data = build(root)
    docs = root / "docs"
    docs.mkdir(exist_ok=True)
    chart = svg_chart(data)
    (docs / "equity.svg").write_text(chart + "\n")
    (docs / "index.html").write_text(html_page(data, chart, repo))
    public = {**data, "rows": [{k: v for k, v in r.items() if k != "points"} for r in data["rows"]]}
    (docs / "data.json").write_text(json.dumps(public, indent=1) + "\n")
    readme = root / "README.md"
    if readme.exists():
        text = readme.read_text()
        if START in text and END in text:
            head, rest = text.split(START, 1)
            _, tail = rest.split(END, 1)
            readme.write_text(head + START + "\n" + markdown_table(data) + "\n" + END + tail)
    return data
