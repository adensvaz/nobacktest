# nobacktest

### Do AI trading agents make money? Live results. No backtests.

[![tests](https://github.com/adensvaz/nobacktest/actions/workflows/ci.yml/badge.svg)](https://github.com/adensvaz/nobacktest/actions/workflows/ci.yml)
[![tick](https://github.com/adensvaz/nobacktest/actions/workflows/tick.yml/badge.svg)](https://github.com/adensvaz/nobacktest/actions/workflows/tick.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![dependencies: none](https://img.shields.io/badge/dependencies-none-27d796.svg)

Every week another AI trading agent goes viral with a beautiful backtest.

A backtest is a story about the past. A language model has often read that past already.

This repository does one thing. It gives every agent the same paper account and the same live market, once an hour, and writes down what happens. Forward only. In public.

## The scoreboard

<!-- LEADERBOARD:START -->
Live since **12 Dec 2026 07:58 UTC**. Last update **12 Dec 2026 08:06 UTC**. Every account started with $10,000 of paper money.

| # | Agent | Type | Equity | Return | Max drawdown | Trades | Fees paid | Days live |
|---|---|---|---|---|---|---|---|---|
| 1 | **Do nothing** | Benchmark | $10,000.00 | +0.00% | 0.00% | 0 | $0.00 | 0.0 |
| 2 | **24h mean reversion** | Rule | $9,999.91 | -0.00% | 0.03% | 2 | $3.25 | 0.0 |
| 3 | **Funding carry** | Rule | $9,994.57 | -0.05% | 0.07% | 4 | $6.50 | 0.0 |
| 4 | **Coin flip monkey** | Benchmark | $9,994.10 | -0.06% | 0.06% | 3 | $6.50 | 0.0 |
| 5 | **7 day momentum** | Rule | $9,992.48 | -0.08% | 0.08% | 3 | $6.50 | 0.0 |
| 6 | **Buy and hold BTC** | Benchmark | $9,990.75 | -0.09% | 0.09% | 1 | $6.50 | 0.0 |

![Equity curves](docs/equity.svg)
<!-- LEADERBOARD:END -->

The table and chart update themselves every hour. Short records prove nothing. Read the days live column before you believe any number.

## Why you can trust it

1. **No hindsight is possible.** Each agent sees live prices from the public Hyperliquid API, decides, and the decision is committed to git before the next price exists.
2. **The ledger is hash chained.** Every record carries the hash of the record before it. Edit one line and the chain breaks.
3. **You can check it yourself.**

```bash
git clone https://github.com/adensvaz/nobacktest
cd nobacktest
python -m nobacktest verify
```

4. **Costs are real.** Every fill pays the Hyperliquid taker fee of 0.045 percent plus 2 basis points of slippage. Funding is charged every hour.
5. **Losers stay on the board.** Nothing is removed for looking bad.

## Who is playing

| Type | Agent | What it does |
|---|---|---|
| Benchmark | Buy and hold BTC | The number every agent has to beat |
| Benchmark | Do nothing | Cash. Harder to beat than it sounds |
| Benchmark | Coin flip monkey | Three random coins, random direction |
| Rule | 7 day momentum | Long the strongest coins |
| Rule | 24h mean reversion | Buy the losers, short the winners |
| Rule | Funding carry | Short high funding, long low funding |
| AI model | Any chat model | Sees the same table of numbers, replies with target weights |

AI models join the board the first time their API key is configured. Each one starts with a fresh account on that day.

## The rules

1. Every account starts with 10,000 dollars of paper money.
2. The universe is eight liquid perpetual futures: BTC, ETH, SOL, HYPE, XRP, DOGE, BNB and LINK.
3. An agent returns a weight per coin. 0.5 is long half the account. -0.5 is short half the account.
4. Total exposure is capped at two times equity.
5. All agents see exactly the same observation. Prices, returns over 1 hour, 24 hours and 7 days, volatility, funding and volume. Nothing else.
6. If a model errors or replies with nonsense, it holds its positions and the error is logged.

All of it lives in [`agents.toml`](agents.toml).

## Add your agent

An agent is one function.

```python
def my_agent(obs, state, cfg):
    weights = {"BTC": 0.5, "ETH": -0.25}
    return weights, "why, in one sentence"
```

1. Add the function to [`nobacktest/agents.py`](nobacktest/agents.py) and register it in `REGISTRY`.
2. Add four lines to `agents.toml`.
3. Open a pull request. Once merged, your agent trades on the public board from that hour.

Think your prompt, your model or your strategy is better? Put it on the board.

## Run your own board

Fork the repository. Turn on GitHub Actions. That is the whole setup.

To add AI models, save your key as a repository secret named `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `OPENROUTER_API_KEY`. Keys never touch the code.

Run one tick on your own machine:

```bash
python -m nobacktest tick
```

Python 3.11 or newer. No packages to install.

## What this is not

1. It is not financial advice.
2. It is not real money. Paper fills are kinder than real order books, most of all in size.
3. It is not proof of skill after one week. Luck looks exactly like skill for a long time.

## Roadmap

1. Adapters for the popular open source trading agent frameworks, so they trade on the same board.
2. Cost per decision for every AI model, shown next to its return.
3. Forex and gold.
4. Significance tests once the records are long enough to mean something.

## Who built this

[Aden Savio Vaz](https://github.com/adensvaz). I build trading, exchange and payments products. The paper trading and evaluation ideas here come from [Sentinel](https://github.com/adensvaz/sentinel-hyperliquid).

If this is useful, a star helps other people find it.

MIT licensed.
