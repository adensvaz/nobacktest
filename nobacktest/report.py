"""Turn the ledger into a leaderboard, charts, agent pages and a weekly report."""

from __future__ import annotations

import html
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import ledger, science
from .account import Rules
from .engine import DECISIONS, EQUITY, TICKS, load_config, load_state, parse_iso

START, END = "<!-- LEADERBOARD:START -->", "<!-- LEADERBOARD:END -->"
COLORS = ["#4f8cff", "#27d796", "#ff5d6c", "#f5a524", "#a78bfa", "#22d3ee",
          "#f472b6", "#94a3b8", "#84cc16", "#fb923c", "#e879f9", "#facc15"]
GROUPS = {"llm": "AI model", "rule": "Rule", "benchmark": "Benchmark", "community": "Community", "meta": "Evolution"}
BTC_ID, MONKEY_ID = "hodl-btc", "coin-flip"
MIN_DAYS_FOR_SHARPE = 7.0


def _fmt_day(ts) -> str:
    if not ts:
        return "not started"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d %b %Y %H:%M UTC")


def _value_at(points: list, ts: float):
    """Last recorded equity at or before ts."""
    found = None
    for t, e in points:
        if t > ts:
            break
        found = e
    return found


def _sharpe(points: list):
    """Annualised Sharpe from the equity series. Needs a week of data to mean anything."""
    if len(points) < 3 or (points[-1][0] - points[0][0]) / 86400 < MIN_DAYS_FOR_SHARPE:
        return None
    rets, gaps = [], []
    for (t0, e0), (t1, e1) in zip(points, points[1:]):
        if e0 > 0 and t1 > t0:
            rets.append(e1 / e0 - 1)
            gaps.append(t1 - t0)
    if len(rets) < 3:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    if var <= 0:
        return None
    periods_per_year = 365 * 86400 / (sum(gaps) / len(gaps))
    return round(mean / math.sqrt(var) * math.sqrt(periods_per_year), 2)


def build(root: Path) -> dict:
    cfg = load_config(root)
    rules = Rules(**cfg.get("rules", {}))
    state = load_state(root)
    series: dict[str, list] = {}
    for row in ledger.read(root / EQUITY):
        series.setdefault(row["agent"], []).append((parse_iso(row["ts"]), row["equity"]))
    log: dict[str, list] = {}
    for row in ledger.read(root / DECISIONS):
        log.setdefault(row["agent"], []).append(row)

    btc = series.get(BTC_ID, [])
    ticks = ledger.read(root / TICKS)
    starts = {datetime.fromtimestamp(pts[0][0], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
              for pts in series.values()}
    crowd = science.luck_cone(ticks, parse_iso, starts) if ticks else {"cone": [], "snapshots": {}, "final": [], "start_equity": rules.start_equity}
    first_tick_ts = parse_iso(ticks[0]["ts"]) if ticks else None
    rows = []
    for spec in cfg["agent"]:
        agent_id = spec["id"]
        acct = state["accounts"].get(agent_id)
        if not acct or agent_id not in series:
            continue
        pts = series[agent_id]
        ret = acct["equity"] / rules.start_equity - 1
        vs_btc = None
        btc_start = None
        if btc:  # an agent that joined later is compared with bitcoin from its own first day
            btc_start = rules.start_equity if btc[0][0] >= pts[0][0] else _value_at(btc, pts[0][0])
        if btc_start and agent_id != BTC_ID:
            vs_btc = ret - (btc[-1][1] / btc_start - 1)
        decisions = log.get(agent_id, [])
        usage = state["usage"].get(agent_id)
        cost = None
        if usage and spec.get("usd_per_mtok_in") is not None:
            cost = (usage["tokens_in"] * float(spec["usd_per_mtok_in"])
                    + usage["tokens_out"] * float(spec.get("usd_per_mtok_out", 0))) / 1e6
        prices = acct.get("last_prices", {})
        evidence = science.agent_evidence(pts, btc)
        start_key = datetime.fromtimestamp(pts[0][0], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        base = None if pts[0][0] == first_tick_ts else crowd["snapshots"].get(start_key)
        luck = science.luck_percentile(ret, base, crowd["final"], crowd["start_equity"])
        rows.append(
            {
                "id": agent_id,
                "label": spec.get("label", agent_id),
                "group": spec.get("group", "rule"),
                "model": spec.get("model"),
                "author": spec.get("author"),
                "equity": round(acct["equity"], 2),
                "return_pct": round(ret * 100, 2),
                "vs_btc_pct": None if vs_btc is None else round(vs_btc * 100, 2),
                "sharpe": _sharpe(pts),
                "evidence": round(evidence["e"], 4),
                "evidence_vs_cash": round(evidence["e_vs_cash"], 4),
                "evidence_vs_btc": round(evidence["e_vs_btc"], 4),
                "evidence_clipped": evidence["clipped"],
                "luck_pct": None if luck is None else round(luck * 100, 1),
                "proven": False,
                "days_to_proof": None,
                "max_drawdown_pct": round(acct["max_drawdown"] * 100, 2),
                "trades": acct["trades"],
                "fees": round(acct["fees"], 2),
                "funding": round(acct["funding"], 2),
                "days_live": round((pts[-1][0] - pts[0][0]) / 86400, 1),
                "errors": sum(1 for d in decisions if d.get("error")),
                "last_reason": next((d["reason"] for d in reversed(decisions) if d.get("reason")), ""),
                "positions": {
                    c: round(q * prices.get(c, 0) / acct["equity"], 3)
                    for c, q in acct["positions"].items() if acct["equity"] > 0
                },
                "usage": usage,
                "cost_usd": None if cost is None else round(cost, 4),
                "points": pts,
                "decisions": decisions[-30:],
            }
        )
    rows.sort(key=lambda r: r["return_pct"], reverse=True)
    family = {r["id"]: r["evidence"] for r in rows if r["group"] != "benchmark"}
    proven = science.e_bh(family) if family else set()
    threshold = len(family) / science.ALPHA if family else None
    for r in rows:
        r["proven"] = r["id"] in proven
        if threshold and r["group"] != "benchmark":
            eta = science.days_to_proof(r["evidence"], r["days_live"], threshold)
            r["days_to_proof"] = None if eta is None else round(eta)
    all_ts = [p[0] for r in rows for p in r["points"]]
    return {
        "cone": crowd["cone"],
        "monkeys": len(crowd["final"]),
        "proof_threshold": threshold,
        "start_equity": rules.start_equity,
        "universe": cfg["universe"],
        "first_tick": min(all_ts) if all_ts else None,
        "last_tick": max(all_ts) if all_ts else None,
        "rows": rows,
    }


def headline(data: dict) -> str:
    """One honest sentence about where the board stands."""
    rows = data["rows"]
    players = [r for r in rows if r["group"] != "benchmark"]
    if not players:
        return "No agents are trading yet."
    by_id = {r["id"]: r for r in rows}
    parts = []
    if BTC_ID in by_id:
        n = sum(1 for r in players if r["return_pct"] > by_id[BTC_ID]["return_pct"])
        parts.append(f"{n} of {len(players)} agents are ahead of buy and hold bitcoin")
    if MONKEY_ID in by_id:
        n = sum(1 for r in players if r["return_pct"] < by_id[MONKEY_ID]["return_pct"])
        parts.append(f"{n} are losing to the coin flip")
    proven = sum(1 for r in players if r["proven"])
    parts.append("no agent has statistical proof of skill yet" if proven == 0
                 else f"{proven} {'agent has' if proven == 1 else 'agents have'} statistical proof of skill")
    days = max((r["days_live"] for r in rows), default=0)
    note = "" if days >= 30 else f" The board is {days:g} days old, so this is noise, not proof."
    return ". ".join(p[0].upper() + p[1:] for p in parts) + "." + note


def _signed(v, suffix="%"):
    return "n/a" if v is None else f"{v:+.2f}{suffix}"


def _evidence(r: dict) -> str:
    e = r["evidence"]
    text = f"{e:.2f}" if e < 100 else f"{e:,.0f}"
    return f"{text} proven" if r["proven"] else text


def _luck(r: dict) -> str:
    return "n/a" if r["luck_pct"] is None else f"{r['luck_pct']:.0f}%"


def markdown_table(data: dict) -> str:
    if not data["rows"]:
        return "_The scoreboard has not ticked yet._"
    out = [
        f"**{headline(data)}**",
        "",
        f"Live since {_fmt_day(data['first_tick'])}. Last update {_fmt_day(data['last_tick'])}. "
        f"Every account started with ${data['start_equity']:,.0f} of paper money.",
        "",
        "| # | Agent | Type | Return | vs BTC | Evidence | Beats random traders | Max drawdown | Fees paid | Days live |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(data["rows"], start=1):
        out.append(
            f"| {i} | [**{r['label']}**](https://adensvaz.github.io/nobacktest/agents/{r['id']}.html) | "
            f"{GROUPS.get(r['group'], r['group'])} | {r['return_pct']:+.2f}% | {_signed(r['vs_btc_pct'])} | "
            f"{_evidence(r)} | {_luck(r)} | {r['max_drawdown_pct']:.2f}% | ${r['fees']:,.2f} | {r['days_live']} |"
        )
    out += [
        "",
        "**Evidence** is the wealth of a skeptic who starts with 1 and bets, hour by hour, that the agent has an edge "
        "over both cash and bitcoin. 1.00 means no evidence. An agent is marked proven only when it passes a "
        "5 percent false discovery test across all agents. You may check this number as often as you like. It stays valid.",
        "",
        f"**Beats random traders** is the share of {data['monkeys']} random traders the agent beat, at the same costs. "
        "The grey band in the chart is where 90 percent of them are. [How the science works](docs/SCIENCE.md).",
        "",
        "![Equity curves](docs/equity.svg)",
    ]
    return "\n".join(out)


def svg_chart(rows: list, base: float, width: int = 920, height: int = 380, legend: bool = True, cone=None) -> str:
    pad_l, pad_r, pad_t, pad_b = 56, (220 if legend else 20), 20, 34
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    cone = cone or []
    pts_all = [(t, (e / base - 1) * 100) for r in rows for t, e in r["points"]]
    pts_all += [(t, (v / base - 1) * 100) for t, lo5, _, hi95 in cone for v in (lo5, hi95)]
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
    if len(cone) > 1:
        upper = [(x(t), y((hi95 / base - 1) * 100)) for t, _, _, hi95 in cone]
        lower = [(x(t), y((lo5 / base - 1) * 100)) for t, lo5, _, _ in reversed(cone)]
        band = " ".join(f"{a:.1f},{b:.1f}" for a, b in upper + lower)
        parts.append(f'<polygon points="{band}" fill="#8b949e" fill-opacity="0.13"/>')
        mid = " ".join(f"{x(t):.1f},{y((m / base - 1) * 100):.1f}" for t, _, m, _ in cone)
        parts.append(f'<polyline points="{mid}" fill="none" stroke="#8b949e" stroke-width="1" stroke-dasharray="2 4"/>')
        if legend:
            ly = pad_t + 14 + len(rows) * 20 + 8
            parts.append(f'<rect x="{pad_l + plot_w + 16}" y="{ly - 9}" width="10" height="10" rx="2" fill="#8b949e" fill-opacity="0.35"/>')
            parts.append(f'<text x="{pad_l + plot_w + 32}" y="{ly}" fill="#8b949e">90% of random traders</text>')
    parts.append(f'<text x="{pad_l}" y="{height - 10}" fill="#8b949e">{_fmt_day(t0)}</text>')
    parts.append(f'<text x="{pad_l + plot_w}" y="{height - 10}" fill="#8b949e" text-anchor="end">{_fmt_day(t1)}</text>')
    for i, r in enumerate(rows):
        color = r.get("color") or COLORS[i % len(COLORS)]
        coords = [(x(t), y((e / base - 1) * 100)) for t, e in r["points"]]
        if len(coords) > 1:
            path = " ".join(f"{a:.1f},{b:.1f}" for a, b in coords)
            parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
        cx, cy = coords[-1]
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.5" fill="{color}"/>')
        if legend:
            ly = pad_t + 14 + i * 20
            parts.append(f'<rect x="{pad_l + plot_w + 16}" y="{ly - 9}" width="10" height="10" rx="2" fill="{color}"/>')
            parts.append(
                f'<text x="{pad_l + plot_w + 32}" y="{ly}" fill="#c9d1d9">'
                f'{html.escape(r["label"][:24])} {r["return_pct"]:+.1f}%</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


CSS = """
body{margin:0;background:#0d1117;color:#c9d1d9;font:16px/1.5 system-ui,sans-serif}
main{max-width:1020px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:34px;margin:0 0 6px;color:#fff} h2{color:#fff;margin:32px 0 8px}
.sub{color:#8b949e;margin:0 0 20px} .lead{font-size:19px;color:#fff;margin:0 0 18px}
table{width:100%;border-collapse:collapse;margin:16px 0;font-size:14px}
th,td{padding:9px 8px;border-bottom:1px solid #21262d;text-align:left;vertical-align:top}
th{color:#8b949e;font-weight:600} .up{color:#27d796} .down{color:#ff5d6c}
.why{color:#8b949e;font-size:12px;max-width:340px} a{color:#4f8cff;text-decoration:none}
.box{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:16px 18px;margin:20px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0}
.card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:12px 14px}
.card b{display:block;font-size:22px;color:#fff} .card span{color:#8b949e;font-size:12px}
svg{width:100%;height:auto;border-radius:10px;border:1px solid #21262d} code{color:#e6edf3}
"""


def _page(title: str, description: str, body: str) -> str:
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f'<meta name="description" content="{html.escape(description)}">\n'
        f'<meta property="og:title" content="{html.escape(title)}">\n'
        f'<meta property="og:description" content="{html.escape(description)}">\n'
        '<meta property="og:image" content="https://adensvaz.github.io/nobacktest/card.png">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        f"<style>{CSS}</style></head><body><main>\n{body}\n</main></body></html>\n"
    )


def _cls(v) -> str:
    return "up" if (v or 0) >= 0 else "down"


def index_page(data: dict, chart: str, repo: str) -> str:
    body = []
    for i, r in enumerate(data["rows"], start=1):
        body.append(
            f"<tr><td>{i}</td><td><a href='agents/{r['id']}.html'><b>{html.escape(r['label'])}</b></a>"
            f"<div class='why'>{html.escape(r['last_reason'])}</div></td>"
            f"<td>{GROUPS.get(r['group'], r['group'])}</td>"
            f"<td class='{_cls(r['return_pct'])}'>{r['return_pct']:+.2f}%</td>"
            f"<td class='{_cls(r['vs_btc_pct'])}'>{_signed(r['vs_btc_pct'])}</td>"
            f"<td>{_evidence(r)}</td><td>{_luck(r)}</td>"
            f"<td>{r['max_drawdown_pct']:.2f}%</td>"
            f"<td>${r['fees']:,.2f}</td><td>{r['days_live']}</td></tr>"
        )
    return _page(
        "nobacktest: do AI trading agents make money?",
        "A live, forward only scoreboard for AI trading agents. Every decision is written down before the market moves. No backtests.",
        f"""<h1>Do AI trading agents make money?</h1>
<p class="sub">Live results. No backtests. Live since {_fmt_day(data['first_tick'])}. Last update {_fmt_day(data['last_tick'])}.</p>
<p class="lead">{html.escape(headline(data))}</p>
{chart}
<table><thead><tr><th>#</th><th>Agent</th><th>Type</th><th>Return</th><th>vs BTC</th><th>Evidence</th><th>Beats random traders</th><th>Max drawdown</th><th>Fees paid</th><th>Days live</th></tr></thead>
<tbody>{''.join(body)}</tbody></table>
<div class="box"><b>Skill or luck?</b> <b>Evidence</b> is the wealth of a skeptic who starts with 1 and bets, hour by hour, that the agent has an edge over both cash and bitcoin. If the agent has no edge, the skeptic cannot get rich. 1.00 means no evidence. An agent is marked proven only when it passes a 5 percent false discovery test across all agents. Unlike a p value, this number stays valid however often you look. <b>Beats random traders</b> is the share of {data['monkeys']} random traders the agent beat at the same costs. The grey band is where 90 percent of them are. <a href="https://github.com/{repo}/blob/main/docs/SCIENCE.md">How the science works</a>.</div>
<div class="box"><b>How to check this yourself.</b> Every tick stores the raw prices, every decision and every balance in a hash chained ledger, committed to git before the next price arrives. Clone the repository and run <code>python -m nobacktest verify</code>. It replays the whole board from the raw prices and checks every number.</div>
<p>Paper money only. Nothing here is financial advice. <a href="https://github.com/{repo}">Source, full ledger and how to add your agent</a>. <a href="https://github.com/{repo}/tree/main/docs/weekly">Weekly reports</a>.</p>""",
    )


def _proof_line(r: dict) -> str:
    if r["proven"]:
        return "This agent has passed the 5 percent false discovery test. The evidence of skill is statistically sound."
    if r["group"] == "benchmark":
        return "This is a benchmark. It is here to be beaten, not to be proven."
    if r["days_to_proof"]:
        return (f"Not proven. At its current pace it would need about {r['days_to_proof']:,} more days. "
                "That is a pace, not a promise: edges fade and luck reverses.")
    return "Not proven. There is no evidence of an edge so far."


def agent_page(r: dict, data: dict, repo: str) -> str:
    chart = svg_chart([{**r, "color": "#4f8cff"}], data["start_equity"], legend=False)
    pos = "".join(
        f"<tr><td>{c}</td><td class='{_cls(w)}'>{'Long' if w > 0 else 'Short'}</td><td>{abs(w) * 100:.1f}% of equity</td></tr>"
        for c, w in sorted(r["positions"].items(), key=lambda kv: -abs(kv[1]))
    ) or "<tr><td colspan='3'>No open positions. All cash.</td></tr>"
    log = ""
    for d in reversed(r["decisions"]):
        if d.get("error"):
            what = f"<span class='down'>Error, positions held:</span> {html.escape(d['error'])}"
        else:
            w = d.get("weights") or {}
            what = ", ".join(f"{c} {v:+.2f}" for c, v in sorted(w.items())) or "cash"
        log += f"<tr><td>{d['ts'].replace('T', ' ').replace('Z', '')}</td><td>{what}</td><td class='why'>{html.escape(d.get('reason') or '')}</td></tr>"
    cards = [
        (f"{r['return_pct']:+.2f}%", "Return"), (_signed(r["vs_btc_pct"]), "vs buy and hold BTC"),
        (_evidence(r), "Evidence of skill (1 is none)"), (_luck(r), "Random traders beaten"),
        (f"{r['evidence_vs_cash']:.2f}", "Evidence vs cash"), (f"{r['evidence_vs_btc']:.2f}", "Evidence vs bitcoin"),
        ("n/a" if r["sharpe"] is None else f"{r['sharpe']:.2f}", "Sharpe"),
        (f"{r['max_drawdown_pct']:.2f}%", "Max drawdown"), (str(r["trades"]), "Trades"),
        (f"${r['fees']:,.2f}", "Fees paid"), (("-" if r["funding"] < 0 else "") + f"${abs(r['funding']):,.2f}", "Net funding received"),
        (f"{r['days_live']}", "Days live"),
    ]
    if r["usage"]:
        cards.append((f"{r['usage']['tokens_in'] + r['usage']['tokens_out']:,}", f"Tokens over {r['usage']['calls']} calls"))
    if r["cost_usd"] is not None:
        cards.append((f"${r['cost_usd']:,.2f}", "Model cost so far"))
    meta = GROUPS.get(r["group"], r["group"])
    if r["model"]:
        meta += f" · {html.escape(r['model'])}"
    if r["author"]:
        meta += f" · by {html.escape(r['author'])}"
    return _page(
        f"{r['label']} on nobacktest",
        f"{r['label']}: {r['return_pct']:+.2f}% after {r['days_live']} days of live paper trading. Every decision is public.",
        f"""<p><a href="../">← Back to the board</a></p>
<h1>{html.escape(r['label'])}</h1><p class="sub">{meta}</p>
<div class="cards">{''.join(f"<div class='card'><b>{v}</b><span>{k}</span></div>" for v, k in cards)}</div>
{chart}
<p class="sub">{_proof_line(r)}</p>
<h2>Open positions</h2><table><tbody>{pos}</tbody></table>
<h2>Latest decisions</h2>
<table><thead><tr><th>Time (UTC)</th><th>Target weights</th><th>Why</th></tr></thead><tbody>{log}</tbody></table>
<p>The full history is in <a href="https://github.com/{repo}/blob/main/ledger/decisions.jsonl">the ledger</a>.</p>""",
    )


def weekly(root: Path, data: dict, now: float | None = None) -> Path | None:
    """Write a report for the last full week (Monday to Sunday, UTC). Once per week."""
    now_dt = datetime.fromtimestamp(now if now is not None else (data["last_tick"] or 0), tz=timezone.utc)
    this_monday = (now_dt - timedelta(days=now_dt.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    start, end = this_monday - timedelta(days=7), this_monday
    iso_year, iso_week, _ = start.isocalendar()
    path = root / "docs" / "weekly" / f"{iso_year}-W{iso_week:02d}.md"
    if path.exists() or not data["rows"]:
        return None
    lines = []
    for r in data["rows"]:
        first_t, first_e = r["points"][0]
        a = _value_at(r["points"], start.timestamp()) or (first_e if first_t < end.timestamp() else None)
        b = _value_at(r["points"], end.timestamp())
        if a and b:
            lines.append((b / a - 1, r, b))
    if not lines:
        return None
    lines.sort(key=lambda x: -x[0])
    best, worst = lines[0], lines[-1]
    out = [
        f"# Week {iso_week}, {iso_year}",
        "",
        f"{start:%d %b} to {end - timedelta(days=1):%d %b %Y}, UTC.",
        "",
        f"**Best of the week:** {best[1]['label']} at {best[0] * 100:+.2f}%. "
        f"**Worst:** {worst[1]['label']} at {worst[0] * 100:+.2f}%.",
        "",
        "| # | Agent | Type | This week | Since start |",
        "|---|---|---|---|---|",
    ]
    for i, (wk, r, eq) in enumerate(lines, start=1):
        since = (eq / data["start_equity"] - 1) * 100
        out.append(f"| {i} | {r['label']} | {GROUPS.get(r['group'], r['group'])} | {wk * 100:+.2f}% | {since:+.2f}% |")
    out += [
        "",
        "## Ready to post",
        "",
        f"> Week {iso_week} on nobacktest. {best[1]['label']} led at {best[0] * 100:+.2f}%. "
        f"{worst[1]['label']} was last at {worst[0] * 100:+.2f}%. Live paper trading, every decision public, no backtests. "
        "https://adensvaz.github.io/nobacktest/",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out))
    reports = sorted(p.stem for p in path.parent.glob("*-W*.md"))
    index = "# Weekly reports\n\n" + "\n".join(f"- [{name}]({name}.md)" for name in reversed(reports)) + "\n"
    (path.parent / "README.md").write_text(index)
    return path


def write(root: Path, repo: str = "adensvaz/nobacktest") -> dict:
    data = build(root)
    docs = root / "docs"
    (docs / "agents").mkdir(parents=True, exist_ok=True)
    chart = svg_chart(data["rows"], data["start_equity"], cone=data["cone"])
    (docs / "equity.svg").write_text(chart + "\n")
    (docs / "index.html").write_text(index_page(data, chart, repo))
    for r in data["rows"]:
        (docs / "agents" / f"{r['id']}.html").write_text(agent_page(r, data, repo))
    public = {**{k: v for k, v in data.items() if k != "cone"}, "headline": headline(data),
              "rows": [{k: v for k, v in r.items() if k not in ("points", "decisions")} for r in data["rows"]]}
    (docs / "data.json").write_text(json.dumps(public, indent=1) + "\n")
    if data["rows"]:
        top = data["rows"][0]
        badge = {"schemaVersion": 1, "label": "leading", "message": f"{top['label']} {top['return_pct']:+.2f}%",
                 "color": "brightgreen" if top["return_pct"] >= 0 else "red"}
        (docs / "badge.json").write_text(json.dumps(badge) + "\n")
    weekly(root, data)
    readme = root / "README.md"
    if readme.exists():
        text = readme.read_text()
        if START in text and END in text:
            head, rest = text.split(START, 1)
            _, tail = rest.split(END, 1)
            readme.write_text(head + START + "\n" + markdown_table(data) + "\n" + END + tail)
    return data
