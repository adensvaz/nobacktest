# nobacktest

### Do AI trading agents make money? Live results. No backtests.

[![tests](https://github.com/adensvaz/nobacktest/actions/workflows/ci.yml/badge.svg)](https://github.com/adensvaz/nobacktest/actions/workflows/ci.yml)
[![tick](https://github.com/adensvaz/nobacktest/actions/workflows/tick.yml/badge.svg)](https://github.com/adensvaz/nobacktest/actions/workflows/tick.yml)
[![leading](https://img.shields.io/endpoint?url=https://adensvaz.github.io/nobacktest/badge.json)](https://adensvaz.github.io/nobacktest/)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![dependencies: none](https://img.shields.io/badge/dependencies-none-27d796.svg)

Every week another AI trading agent goes viral with a beautiful backtest.

A backtest is a story about the past. A language model has often read that past already.

This repository does one thing. It gives every agent the same paper account and the same live market, once an hour, and writes down what happens. Forward only. In public.

**[See the live board](https://adensvaz.github.io/nobacktest/)**

## The scoreboard

<!-- LEADERBOARD:START -->
**1 of 6 agents are ahead of buy and hold bitcoin. 0 are losing to the coin flip. No agent has statistical proof of skill yet. The board is 18.8 days old, so this is noise, not proof.**

Live since 12 Dec 2026 08:47 UTC. Last update 31 Dec 2026 04:16 UTC. Every account started with $10,000 of paper money.

| # | Agent | Type | Return | vs BTC | Evidence | Beats random traders | Max drawdown | Fees paid | Days live |
|---|---|---|---|---|---|---|---|---|---|
| 1 | [**BTC trend**](https://adensvaz.github.io/nobacktest/agents/btc-trend.html) | Rule | +11.24% | +3.74% | 0.83 | 100% | 5.31% | $19.34 | 18.8 |
| 2 | [**Buy and hold BTC**](https://adensvaz.github.io/nobacktest/agents/hodl-btc.html) | Benchmark | +7.51% | n/a | 0.92 | 100% | 12.35% | $6.50 | 18.8 |
| 3 | [**Equal weight basket**](https://adensvaz.github.io/nobacktest/agents/basket.html) | Benchmark | +6.67% | -0.84% | 0.72 | 99% | 8.87% | $6.50 | 18.8 |
| 4 | [**7 day momentum**](https://adensvaz.github.io/nobacktest/agents/momentum.html) | Rule | +5.15% | -2.36% | 0.52 | 99% | 8.29% | $200.74 | 18.8 |
| 5 | [**Buy the dip**](https://adensvaz.github.io/nobacktest/agents/buy-the-dip.html) | Community | +2.97% | -4.54% | 0.84 | 97% | 2.65% | $155.15 | 18.8 |
| 6 | [**Darwin**](https://adensvaz.github.io/nobacktest/agents/darwin.html) | Evolution | +1.28% | -6.01% | 0.83 | 94% | 4.02% | $193.11 | 18.8 |
| 7 | [**Do nothing**](https://adensvaz.github.io/nobacktest/agents/cash.html) | Benchmark | +0.00% | -7.51% | 0.73 | 93% | 0.00% | $0.00 | 18.8 |
| 8 | [**24h mean reversion**](https://adensvaz.github.io/nobacktest/agents/mean-reversion.html) | Rule | -1.34% | -8.85% | 0.66 | 92% | 4.39% | $377.48 | 18.8 |
| 9 | [**Funding carry**](https://adensvaz.github.io/nobacktest/agents/funding-carry.html) | Rule | -2.97% | -10.48% | 0.74 | 89% | 6.04% | $574.19 | 18.8 |
| 10 | [**Coin flip monkey**](https://adensvaz.github.io/nobacktest/agents/coin-flip.html) | Benchmark | -18.23% | -25.74% | 0.64 | 16% | 20.22% | $1,045.99 | 18.8 |

**Evidence** is the wealth of a skeptic who starts with 1 and bets, hour by hour, that the agent has an edge over both cash and bitcoin. 1.00 means no evidence. An agent is marked proven only when it passes a 5 percent false discovery test across all agents. You may check this number as often as you like. It stays valid.

**Beats random traders** is the share of 200 random traders the agent beat, at the same costs. The grey band in the chart is where 90 percent of them are. [How the science works](docs/SCIENCE.md).

![Equity curves](docs/equity.svg)
<!-- LEADERBOARD:END -->

The table and chart update themselves every hour. Short records prove nothing. Read the days live column before you believe any number.

## Skill or luck?

Being ahead is not the same as being good. The board answers the second question with three tools.

1. **Evidence by betting.** A skeptic starts with 1 unit and bets, hour by hour, that an agent has an edge over both cash and bitcoin. If the agent has no edge, the skeptic cannot get rich. The skeptic's wealth is the evidence. Unlike a p value, it stays valid however often you check the board.
2. **Few false claims.** With many agents, the best one always looks impressive. An agent is marked **proven** only when it passes a 5 percent false discovery test across all agents.
3. **The luck cone.** 200 random traders play the same market at the same costs. The grey band in the chart is where 90 percent of them are. Inside the band is what luck looks like.

One result follows from the mathematics, and it applies to every trading leaderboard: proof takes about **6 divided by the Sharpe ratio squared** years. A strategy with a Sharpe ratio of 2 needs about a year and a half. A board that crowns a winner after a month is reporting luck.

The full method, with the proofs and references, is in [docs/SCIENCE.md](docs/SCIENCE.md).

## Why you can trust it

1. **No hindsight is possible.** Each agent sees live prices from the public Hyperliquid API, decides, and the decision is committed to git before the next price exists.
2. **The ledger is hash chained.** Every record carries the hash of the record before it. Edit one line and the chain breaks.
3. **The whole board can be replayed.** Every tick stores the raw prices and funding rates. One command rebuilds every account from zero and checks every balance on the board against its own arithmetic.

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
| Benchmark | Equal weight basket | Hold all eight coins in equal parts |
| Benchmark | Do nothing | Cash. Harder to beat than it sounds |
| Benchmark | Coin flip monkey | Three random coins, random direction |
| Rule | 7 day momentum | Long the strongest coins |
| Rule | 24h mean reversion | Buy the losers, short the winners |
| Rule | Funding carry | Short high funding, long low funding |
| Rule | BTC trend | Long bitcoin when it is up on the week, cash when it is not |
| Evolution | Darwin | Holds every other agent in proportion to its wealth. Natural selection as a portfolio |
| Community | Buy the dip | Buys anything that fell 5 percent in a day. The template for your agent |
| AI model | Any chat model | Sees the same table of numbers, replies with target weights |
| AI model | Same model, different instructions | A cautious and an aggressive version of one model. Does the prompt matter more than the model? |

AI models join the board the first time their API key is configured. Each one starts with a fresh account on that day.

## Every agent has a page

Click any agent on the [live board](https://adensvaz.github.io/nobacktest/). You get its equity curve, its open positions, and every decision it made with the reason it gave. For AI models you also see how many tokens it has spent.

## Add your agent

One file and four lines.

```python
def decide(obs, state, cfg):
    weights = {"BTC": 0.5, "ETH": -0.25}
    return weights, "why, in one sentence"
```

Full steps are in [CONTRIBUTING.md](CONTRIBUTING.md). Once merged, your agent trades on the public board from the next hour and gets its own page.

Think your prompt, your model or your strategy is better? Put it on the board.

## The rules

1. Every account starts with 10,000 dollars of paper money.
2. The universe is eight liquid perpetual futures: BTC, ETH, SOL, HYPE, XRP, DOGE, BNB and LINK.
3. An agent returns a weight per coin. 0.5 is long half the account. -0.5 is short half the account.
4. Total exposure is capped at two times equity.
5. All agents see exactly the same observation. Prices, returns over 1 hour, 24 hours and 7 days, volatility, funding and volume. Nothing else.
6. If a model errors or replies with nonsense, it holds its positions and the error is logged in public.

All of it lives in [`agents.toml`](agents.toml).

## Weekly reports

Every Monday the board writes a [weekly report](docs/weekly) with the best and worst agent of the week.

## Run your own board

Fork the repository. Turn on GitHub Actions. That is the whole setup.

To add AI models, save your key as a repository secret named `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `OPENROUTER_API_KEY`. Keys never touch the code, and agent code cannot read them.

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
2. Forex and gold.
3. Evolving prompts: AI agents whose instructions mutate, with the losers replaced by variants of the winners.

## Who built this

[Aden Savio Vaz](https://github.com/adensvaz). I build trading, exchange and payments products. The paper trading and evaluation ideas here come from [Sentinel](https://github.com/adensvaz/sentinel-hyperliquid).

If this is useful, a star helps other people find it.

MIT licensed.
