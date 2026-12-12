"""A paper perpetual futures account. Every agent gets an identical one."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class Rules:
    start_equity: float = 10_000.0
    taker_fee: float = 0.00045  # Hyperliquid base taker fee
    slippage: float = 0.0002  # 2 basis points on every fill
    max_gross: float = 2.0  # total exposure cap, as a multiple of equity
    max_per_coin: float = 1.0  # single coin exposure cap
    band: float = 0.02  # do not trade weight changes smaller than this
    max_funding_hours: float = 6.0  # cap funding accrual across data gaps


@dataclass
class Account:
    equity: float
    positions: dict[str, float] = field(default_factory=dict)  # coin -> signed size
    last_prices: dict[str, float] = field(default_factory=dict)
    last_ts: float = 0.0
    peak: float = 0.0
    max_drawdown: float = 0.0
    trades: int = 0
    fees: float = 0.0
    funding: float = 0.0  # net funding received (negative means paid)
    turnover: float = 0.0

    @classmethod
    def new(cls, rules: Rules) -> "Account":
        return cls(equity=rules.start_equity, peak=rules.start_equity)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Account":
        return cls(**data)

    def weights(self, prices: dict[str, float]) -> dict[str, float]:
        if self.equity <= 0:
            return {}
        return {
            c: q * prices[c] / self.equity
            for c, q in self.positions.items()
            if c in prices and abs(q) > 0
        }

    def mark(self, market: dict[str, dict], ts: float, rules: Rules) -> None:
        """Mark open positions to the new prices and settle funding."""
        hours = 0.0
        if self.last_ts:
            hours = min(max(ts - self.last_ts, 0.0) / 3600.0, rules.max_funding_hours)
        for coin, qty in self.positions.items():
            if coin not in market or qty == 0:
                continue
            price = market[coin]["price"]
            prev = self.last_prices.get(coin, price)
            self.equity += qty * (price - prev)
            # Longs pay shorts when funding is positive.
            pay = qty * price * market[coin]["funding_hourly"] * hours
            self.equity -= pay
            self.funding -= pay
            self.last_prices[coin] = price
        self.last_ts = ts
        self._track_drawdown()

    def rebalance(
        self, target: dict[str, float], market: dict[str, dict], rules: Rules
    ) -> list[dict]:
        """Trade toward target weights. Returns the fills."""
        if self.equity <= 0:
            self.positions = {}
            return []
        target = clean_weights(target, market, rules)
        current = self.weights({c: m["price"] for c, m in market.items()})
        fills = []
        equity = self.equity
        for coin in sorted(set(target) | set(current)):
            if coin not in market:
                continue
            want, have = target.get(coin, 0.0), current.get(coin, 0.0)
            if abs(want - have) < rules.band and not (want == 0.0 and have != 0.0):
                continue
            price = market[coin]["price"]
            notional = (want - have) * equity
            cost = abs(notional) * (rules.taker_fee + rules.slippage)
            self.equity -= cost
            self.fees += cost
            self.turnover += abs(notional)
            self.trades += 1
            qty = want * equity / price
            if qty == 0:
                self.positions.pop(coin, None)
                self.last_prices.pop(coin, None)
            else:
                self.positions[coin] = qty
                self.last_prices[coin] = price
            fills.append(
                {"coin": coin, "from": round(have, 4), "to": round(want, 4),
                 "price": price, "cost": round(cost, 4)}
            )
        self._track_drawdown()
        return fills

    def _track_drawdown(self) -> None:
        self.peak = max(self.peak, self.equity)
        if self.peak > 0:
            self.max_drawdown = max(self.max_drawdown, 1.0 - self.equity / self.peak)


def clean_weights(
    target: dict[str, float], market: dict[str, dict], rules: Rules
) -> dict[str, float]:
    """Drop unknown coins, clip each weight, then scale to the exposure cap."""
    out = {}
    for coin, w in (target or {}).items():
        if coin not in market:
            continue
        try:
            w = float(w)
        except (TypeError, ValueError):
            continue
        if w != w:  # NaN
            continue
        w = max(-rules.max_per_coin, min(rules.max_per_coin, w))
        if w != 0.0:
            out[coin] = w
    gross = sum(abs(w) for w in out.values())
    if gross > rules.max_gross:
        out = {c: w * rules.max_gross / gross for c, w in out.items()}
    return out
