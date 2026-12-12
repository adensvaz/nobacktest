"""Live market data from the public Hyperliquid API. No key needed."""

from __future__ import annotations

import json
import math
import time
import urllib.request

API = "https://api.hyperliquid.xyz/info"


def _post(payload: dict, timeout: int = 20, retries: int = 3):
    body = json.dumps(payload).encode()
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                API, data=body, headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except Exception as exc:  # network errors are retried, then raised
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"market data request failed: {last}")


def snapshot(universe: list[str]) -> dict[str, dict]:
    """Current price, funding and liquidity for each coin in the universe."""
    meta, ctxs = _post({"type": "metaAndAssetCtxs"})
    out: dict[str, dict] = {}
    for asset, ctx in zip(meta["universe"], ctxs):
        name = asset["name"]
        if name not in universe or asset.get("isDelisted") or not ctx.get("midPx"):
            continue
        mark = float(ctx["markPx"])
        out[name] = {
            "price": float(ctx["midPx"]),
            "funding_hourly": float(ctx["funding"]),
            "open_interest_usd": float(ctx["openInterest"]) * mark,
            "volume_24h_usd": float(ctx["dayNtlVlm"]),
        }
    return out


def hourly_closes(coin: str, hours: int = 192) -> list[float]:
    end = int(time.time() * 1000)
    start = end - hours * 3600 * 1000
    rows = _post(
        {
            "type": "candleSnapshot",
            "req": {"coin": coin, "interval": "1h", "startTime": start, "endTime": end},
        }
    )
    return [float(r["c"]) for r in rows]


def features(closes: list[float], price: float) -> dict:
    """Simple return and volatility features from hourly closes."""

    def ret(hours: int):
        if len(closes) <= hours or closes[-hours - 1] <= 0:
            return None
        return price / closes[-hours - 1] - 1.0

    logs = [
        math.log(b / a) for a, b in zip(closes[-25:-1], closes[-24:]) if a > 0 and b > 0
    ]
    vol = None
    if len(logs) >= 12:
        mean = sum(logs) / len(logs)
        var = sum((x - mean) ** 2 for x in logs) / (len(logs) - 1)
        vol = math.sqrt(var) * math.sqrt(24)
    return {"ret_1h": ret(1), "ret_24h": ret(24), "ret_7d": ret(168), "vol_24h": vol}


def observe(universe: list[str]) -> dict[str, dict]:
    """Everything an agent is allowed to see at this tick."""
    snap = snapshot(universe)
    for coin, row in snap.items():
        try:
            row.update(features(hourly_closes(coin), row["price"]))
        except Exception:
            row.update({"ret_1h": None, "ret_24h": None, "ret_7d": None, "vol_24h": None})
    return snap
