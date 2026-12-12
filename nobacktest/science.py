"""The evidence engine: is it skill, or is it luck?

Three tools, all computed from the public ledger and nothing else.

1. Betting evidence (an e-process). A skeptic starts with 1 unit and bets, tick
   by tick, that the agent has an edge. If the agent has none, the skeptic
   cannot get rich. The skeptic's wealth is the evidence. It stays valid no
   matter how often anyone looks at the board.
2. Discovery control (e-BH). With many agents, the best one always looks good.
   This marks agents as proven while keeping the share of false claims low.
3. The luck cone. A crowd of random traders plays the same market at the same
   costs. Their spread is what pure luck looks like.

See docs/SCIENCE.md for the mathematics and the references.
"""

from __future__ import annotations

import hashlib
import math

from .account import Account, Rules

CLIP = 0.10          # hourly excess returns are clipped to plus or minus 10 percent
LAMBDA_MAX = 0.5 / CLIP  # keeps every bet multiplier at or above one half
PRIOR_SECOND_MOMENT = 1e-4
SHRINK = 24
ALPHA = 0.05
MONKEYS = 200
MONKEY_BLOCK_HOURS = 4


def betting_evidence(xs: list[float]) -> dict:
    """Wealth of a skeptic who bets that the conditional mean of xs is positive.

    Null hypothesis: E[x_t | past] <= 0 for every t, with x_t clipped to [-CLIP, CLIP].
    The bet lambda_t uses past data only (an approximate Kelly fraction), stays in
    [0, LAMBDA_MAX], so the wealth is a nonnegative supermartingale under the null.
    By Ville's inequality, P(wealth ever reaches 1/alpha) <= alpha.
    """
    wealth, peak, clipped = 1.0, 1.0, 0
    n, s1, s2 = 0, 0.0, PRIOR_SECOND_MOMENT
    for raw in xs:
        x = max(-CLIP, min(CLIP, raw))
        if x != raw:
            clipped += 1
        mean = s1 / (n + SHRINK)     # shrunk toward zero by a day of pseudo observations
        second = s2 / (n + 1)        # second moment, with a small prior
        lam = max(0.0, min(LAMBDA_MAX, mean / second)) if second > 0 else 0.0
        wealth *= 1.0 + lam * x
        peak = max(peak, wealth)
        n, s1, s2 = n + 1, s1 + x, s2 + x * x
    return {"e": wealth, "peak": peak, "n": n, "clipped": clipped}


def e_bh(evidence: dict[str, float], alpha: float = ALPHA) -> set[str]:
    """The e-BH procedure. Controls the false discovery rate at alpha under any dependence."""
    k_total = len(evidence)
    ranked = sorted(evidence.items(), key=lambda kv: -kv[1])
    passed = 0
    for i, (_, e) in enumerate(ranked, start=1):
        if e >= k_total / (alpha * i):
            passed = i
    return {name for name, _ in ranked[:passed]}


def returns(points: list) -> dict[float, float]:
    """Per tick simple returns, keyed by the timestamp at the end of the tick."""
    return {t1: e1 / e0 - 1.0 for (t0, e0), (t1, e1) in zip(points, points[1:]) if e0 > 0}


def agent_evidence(points: list, btc_points: list) -> dict:
    """Evidence that an agent beats cash, and that it beats buy and hold bitcoin.

    The headline number is the smaller of the two. That is a valid e-value for the
    claim "this agent has an edge over both cash and bitcoin".
    """
    own = returns(points)
    btc = returns(btc_points)
    vs_cash = betting_evidence([own[t] for t in sorted(own)])
    vs_btc = betting_evidence([own[t] - btc[t] for t in sorted(own) if t in btc])
    e = min(vs_cash["e"], vs_btc["e"])
    return {
        "e": e,
        "e_vs_cash": vs_cash["e"],
        "e_vs_btc": vs_btc["e"],
        "ticks": vs_cash["n"],
        "clipped": vs_cash["clipped"] + vs_btc["clipped"],
    }


def days_to_proof(e: float, days_live: float, threshold: float):
    """A rough pace estimate. Not a promise: edges fade and luck reverses."""
    if e <= 1.0 or days_live < 7 or e >= threshold:
        return None
    rate = math.log(e) / days_live
    return math.log(threshold / e) / rate if rate > 0 else None


# ---------- the luck cone ----------

def monkey_weights(index: int, block: int, coins: list[str]) -> dict[str, float]:
    """Three random coins, random direction, one third of equity each. Reproducible forever."""
    digest = hashlib.sha256(f"monkey:{index}:{block}".encode()).digest()
    pool = list(coins)
    picks = {}
    for k in range(min(3, len(pool))):
        coin = pool.pop(digest[k] % len(pool))
        picks[coin] = (1 if digest[8 + k] & 1 else -1) / 3
    return picks


def quantile(sorted_values: list[float], q: float) -> float:
    pos = q * (len(sorted_values) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def luck_cone(ticks: list[dict], parse_ts, snapshots: set[str], n: int = MONKEYS) -> dict:
    """Replay a crowd of random traders through the recorded market, at the real costs."""
    rules = Rules()
    crowd: list[Account] = []
    cone, snaps = [], {}
    prev_block = None
    for row in ticks:
        if "rules" in row:
            rules = Rules(**row["rules"])
        if not crowd:
            crowd = [Account.new(rules) for _ in range(n)]
        ts = parse_ts(row["ts"])
        mkt = {c: {"price": v[0], "funding_hourly": v[1]} for c, v in row["market"].items()}
        coins = sorted(mkt)
        block = int(ts // 3600) // MONKEY_BLOCK_HOURS
        decide = block != prev_block
        prev_block = block
        for i, acct in enumerate(crowd):
            acct.mark(mkt, ts, rules)
            if decide:
                acct.rebalance(monkey_weights(i, block, coins), mkt, rules)
        ranked = sorted(a.equity for a in crowd)
        cone.append((ts, quantile(ranked, 0.05), quantile(ranked, 0.5), quantile(ranked, 0.95)))
        if row["ts"] in snapshots:
            snaps[row["ts"]] = [a.equity for a in crowd]
    return {"cone": cone, "snapshots": snaps, "final": [a.equity for a in crowd], "start_equity": rules.start_equity}


def luck_percentile(agent_return: float, base: list[float] | None, final: list[float], start_equity: float):
    """Share of random traders this agent beat over its own time on the board."""
    if not final:
        return None
    base = base or [start_equity] * len(final)
    beaten = sum(1 for b, f in zip(base, final) if b > 0 and agent_return > f / b - 1.0)
    return beaten / len(final)
