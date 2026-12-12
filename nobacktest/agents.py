"""Agents. Each one sees the same observation and returns target weights.

A weight is a fraction of account equity. 0.5 means long half the account,
-0.5 means short half the account. Add your own agent by writing one function
and registering it in agents.toml.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import urllib.request

Decision = tuple[dict[str, float], str]


def _num(value, default=0.0):
    return default if value is None else value


# ---------- benchmarks and rule based agents (no keys needed) ----------

def hodl_btc(obs, state, cfg) -> Decision:
    return {"BTC": 1.0}, "Benchmark. Buy bitcoin and hold."


def cash(obs, state, cfg) -> Decision:
    return {}, "Benchmark. Do nothing."


def coin_flip(obs, state, cfg) -> Decision:
    seed = hashlib.sha256(f"{state['agent']}:{state['tick_hour']}".encode()).hexdigest()
    rng = random.Random(seed)
    coins = sorted(obs)
    picks = rng.sample(coins, k=min(3, len(coins)))
    weights = {c: rng.choice([-1, 1]) / 3 for c in picks}
    return weights, "Random. Three coins, random direction. The monkey to beat."


def momentum(obs, state, cfg) -> Decision:
    ranked = sorted(obs, key=lambda c: _num(obs[c]["ret_7d"], -9), reverse=True)
    top = [c for c in ranked[:3] if _num(obs[c]["ret_7d"]) > 0]
    if not top:
        return {}, "No coin is up over 7 days. Staying in cash."
    return {c: 1.0 / len(top) for c in top}, "Long the strongest 7 day performers."


def mean_reversion(obs, state, cfg) -> Decision:
    ranked = sorted(obs, key=lambda c: _num(obs[c]["ret_24h"]))
    losers = [c for c in ranked[:2] if _num(obs[c]["ret_24h"]) < 0]
    winners = [c for c in ranked[-2:] if _num(obs[c]["ret_24h"]) > 0]
    weights = {c: 0.25 for c in losers}
    weights.update({c: -0.25 for c in winners})
    return weights, "Buy the worst 24 hour losers, short the best winners."


def funding_carry(obs, state, cfg) -> Decision:
    ranked = sorted(obs, key=lambda c: obs[c]["funding_hourly"])
    n = max(1, len(ranked) // 4)
    weights = {c: 0.5 / n for c in ranked[:n]}
    weights.update({c: -0.5 / n for c in ranked[-n:] if c not in weights})
    return weights, "Short the coins with the highest funding, long the lowest."


# ---------- large language model agents ----------

SYSTEM = (
    "You are a trading agent in a public paper trading competition on crypto "
    "perpetual futures. You are scored on return after fees. Each weight is a "
    "fraction of your account equity: positive is long, negative is short. "
    "Each weight must be between -1 and 1. Total absolute weight above 2 is "
    "scaled down. Coins you leave out are closed. Every trade costs about "
    "0.065 percent of the traded amount, so avoid pointless changes. "
    'Reply with JSON only, in this shape: {"weights": {"BTC": 0.5}, '
    '"reason": "one short sentence"}'
)


def build_prompt(obs: dict, state: dict) -> str:
    lines = ["coin price ret_1h ret_24h ret_7d vol_24h funding_hourly volume_24h_usd"]
    for coin in sorted(obs):
        r = obs[coin]

        def pct(x):
            return "na" if x is None else f"{x * 100:.2f}%"

        lines.append(
            f"{coin} {r['price']:g} {pct(r['ret_1h'])} {pct(r['ret_24h'])} "
            f"{pct(r['ret_7d'])} {pct(r['vol_24h'])} {r['funding_hourly'] * 100:.4f}% "
            f"{r['volume_24h_usd']:.0f}"
        )
    return (
        "Market now:\n" + "\n".join(lines)
        + f"\n\nYour equity: {state['equity']:.2f} (started at {state['start_equity']:.0f})"
        + f"\nYour current weights: {json.dumps(state['weights'])}"
        + "\n\nGive your target weights."
    )


def parse_reply(text: str) -> Decision:
    """Pull the first JSON object out of a model reply."""
    match = re.search(r"\{.*\}", text or "", flags=re.S)
    if not match:
        raise ValueError("no JSON object in reply")
    data = json.loads(match.group(0))
    weights = data.get("weights")
    if not isinstance(weights, dict):
        raise ValueError("reply has no weights object")
    clean = {}
    for coin, w in weights.items():
        if isinstance(w, bool) or not isinstance(w, (int, float)):
            raise ValueError(f"weight for {coin} is not a number")
        clean[str(coin).upper()] = float(w)
    return clean, str(data.get("reason", ""))[:240]


def _http_json(url: str, headers: dict, payload: dict, timeout: int = 90) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


PROVIDERS = {
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
    "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY"),
    "anthropic": ("https://api.anthropic.com/v1/messages", "ANTHROPIC_API_KEY"),
}


def llm_available(cfg: dict) -> bool:
    provider = cfg.get("provider", "openrouter")
    key_env = cfg.get("key_env") or PROVIDERS.get(provider, ("", ""))[1]
    return bool(key_env and os.environ.get(key_env))


def llm(obs, state, cfg) -> Decision:
    provider = cfg.get("provider", "openrouter")
    url, default_env = PROVIDERS.get(provider, (None, None))
    url = cfg.get("base_url") or url
    key = os.environ[cfg.get("key_env") or default_env]
    prompt = build_prompt(obs, state)
    if provider == "anthropic":
        data = _http_json(
            url,
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {"model": cfg["model"], "max_tokens": 400, "system": SYSTEM,
             "messages": [{"role": "user", "content": prompt}]},
        )
        text = "".join(b.get("text", "") for b in data.get("content", []))
    else:
        data = _http_json(
            url,
            {"Authorization": f"Bearer {key}"},
            {"model": cfg["model"], "max_tokens": 400,
             "messages": [{"role": "system", "content": SYSTEM},
                          {"role": "user", "content": prompt}]},
        )
        text = data["choices"][0]["message"]["content"]
    return parse_reply(text)


REGISTRY = {
    "hodl_btc": hodl_btc,
    "cash": cash,
    "coin_flip": coin_flip,
    "momentum": momentum,
    "mean_reversion": mean_reversion,
    "funding_carry": funding_carry,
    "llm": llm,
}
