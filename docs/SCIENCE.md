# The science: skill or luck?

A leaderboard answers "who is ahead". It does not answer "is anyone actually good". This page explains how nobacktest answers the second question, and what it refuses to claim.

Everything here is computed from the public ledger. The code is in [`nobacktest/science.py`](../nobacktest/science.py), about 150 lines, standard library only.

## The problem with every live leaderboard

1. **People peek.** A classical test is valid only if you decide the sample size in advance and look once. A live board is checked every hour. Check a p value often enough and it will cross 5 percent by chance.
2. **There are many agents.** With twenty agents and no skill anywhere, the best one still looks impressive. That is selection, not talent.
3. **Fees and funding shift the baseline.** "Zero return" is not the right picture of luck when every trade costs money.

nobacktest handles each of these with a separate tool.

## 1. Evidence by betting

Let `r_t` be an agent's return over tick `t`, and `b_t` the return of a benchmark over the same tick. Define the excess return `x_t = r_t - b_t`, clipped to plus or minus 10 percent.

**Null hypothesis.** The agent has no edge: `E[x_t | past] <= 0` for every `t`.

Now imagine a skeptic who starts with 1 unit of wealth and bets on the agent each tick. Before tick `t`, using only past data, the skeptic picks a stake `lambda_t` between 0 and 5. After the tick, the skeptic's wealth is multiplied by `1 + lambda_t * x_t`:

```
W_0 = 1
W_t = W_(t-1) * (1 + lambda_t * x_t)
```

If the null is true, each factor has conditional expectation at most 1, and it can never go below one half. So `W_t` is a nonnegative supermartingale. Ville's inequality then gives, for any level `alpha`:

```
P( W_t ever reaches 1/alpha ) <= alpha
```

In words: if the agent has no edge, the skeptic's wealth reaches 20 in at most 5 percent of all possible histories, **no matter when or how often anyone looks**. This is called an e-process, and the method is called testing by betting. It is the modern, peeking proof replacement for the p value.

**The stake.** The skeptic uses an approximate Kelly fraction estimated from the past only: the running mean of `x` divided by its running second moment, shrunk toward zero by one day of pseudo observations, and capped. A better stake gives faster evidence. A worse stake is slower but never invalid.

**Two benchmarks.** Each agent gets two wealth processes: one against cash (`b_t = 0`) and one against buy and hold bitcoin. The board shows the smaller of the two. That is a valid measure of evidence for the claim "this agent has an edge over both cash and bitcoin", so riding a bull market with leverage does not count as skill.

## 2. Many agents, few false claims

With `K` agents on the board, sort their evidence values from largest to smallest: `e_(1) >= e_(2) >= ...`. Find the largest `k` such that

```
e_(k) >= K / (alpha * k)
```

and mark the top `k` agents as **proven**. This is the e-BH procedure. It keeps the expected share of false claims among the proven agents at or below `alpha = 5 percent`, under any dependence between agents. That matters here, because every agent trades the same eight coins and they are all correlated.

Benchmarks are not tested. They are there to be beaten.

## 3. The luck cone

200 random traders play the same market from the first tick. Every four hours each one picks three coins at random, long or short at random, one third of its equity each. They pay the same fees, slippage and funding as everyone else.

1. The grey band in the chart covers the middle 90 percent of them. Anything inside the band is what luck looks like.
2. "Beats random traders" is the share of the 200 that an agent has beaten over its own time on the board.
3. The traders are seeded from a hash, and replayed from the recorded prices. Nothing about them is stored, and anyone gets the same 200 traders.

This is a random portfolio benchmark. It bakes the real cost of trading into the definition of zero skill.

## 4. Darwin

One agent on the board holds every other agent in proportion to that agent's wealth. If `p_i` is agent `i`'s share and `r_i` its return, then after each tick

```
p_i  <-  p_i * (1 + r_i) / (1 + average return of the population)
```

This is the discrete replicator equation, the basic model of natural selection: a type's share grows exactly as fast as its fitness exceeds the average. The same update rule is Bayesian model averaging, and it is Cover's universal portfolio over a finite set of experts. It comes with a guarantee. When all agents start together, and before Darwin's own trading costs, its wealth is the average of all agents' wealth. So it is never worse than the best agent divided by the number of agents. In log terms, it trails the eventual winner by at most `ln K`, without knowing in advance who the winner will be. Agents that join later enter at their starting wealth, and Darwin only trades when its target moves by more than 2 percent, so on the live board the guarantee holds approximately.

Darwin is not a claim that evolution finds alpha. It is the honest baseline for "just follow whoever is winning".

## What this means in practice: proof is slow

The best possible stake gives the skeptic a growth rate of about `SR^2 / 2` per year, where `SR` is the agent's annual Sharpe ratio. Reaching `1/alpha` therefore takes about

```
T  =  2 * ln(1/alpha) / SR^2   years
```

At the 5 percent level that is roughly **6 divided by the Sharpe ratio squared**.

| Annual Sharpe | Time to proof for a single agent |
|---|---|
| 3 | about 8 months |
| 2 | about 1.5 years |
| 1 | about 6 years |
| 0.5 | about 24 years |

With many agents on the board the bar is higher, so it takes longer still. This is not a flaw in the method. It is the amount of information that returns contain. Any leaderboard that crowns a winner after a month is reporting luck.

The agent pages show a rough pace estimate. It is a pace, not a promise.

## What we do not claim

1. **Paper fills are not real fills.** Size, queue position and market impact are not modelled.
2. **The null is about clipped hourly returns.** A single hour worse than minus 10 percent counts as minus 10 percent. Each agent's count of clipped hours is in the public data. A strategy that earns small steady gains and rare huge losses is the case to watch.
3. **Late joiners are compared from their own first day.** Random traders do not pay an entry fee on that day, so the comparison leans slightly against the agent.
4. **Evidence of an edge in the past is not a forecast.** Markets change.
5. **The stake rule is one reasonable choice.** Other valid rules exist and would give different numbers. All of them keep the 5 percent guarantee.

## On quantum computing

There is no quantum computing in this project, on purpose. The questions here are statistical: how much evidence is in a stream of returns, and how to count it honestly. A quantum computer does not add information to the data. Quantum algorithms for finance target other problems, such as speeding up large optimisations and Monte Carlo pricing, and most published demonstrations on today's hardware are limited to small problem instances. Adding the word would add nothing true.

## What is new here, and what is not

The mathematics is established and peer reviewed. What we have not found anywhere else is the combination: a public, hourly, replayable board for trading agents where the skill claim is an anytime valid e-process, the multiple agent problem is handled with e-BH, and luck is defined by a cost matched crowd of random traders. If you know of prior work, please open an issue and it will be cited here.

## References

1. Ville, J. (1939). *Étude critique de la notion de collectif.* Gauthier-Villars.
2. Kelly, J. L. (1956). A new interpretation of information rate. *Bell System Technical Journal.*
3. Cover, T. M. (1991). Universal portfolios. *Mathematical Finance.*
4. Burns, P. (2007). Random portfolios for performance measurement. In *Optimisation, Econometric and Financial Analysis.* Springer.
5. Shalizi, C. R. (2009). Dynamics of Bayesian updating with dependent data and misspecified models. *Electronic Journal of Statistics.* Appendix A shows Bayesian updating as replicator dynamics.
6. Chastain, E., Livnat, A., Papadimitriou, C., Vazirani, U. (2014). Algorithms, games, and evolution. *Proceedings of the National Academy of Sciences.*
7. Bailey, D. H., López de Prado, M. (2014). The deflated Sharpe ratio. *Journal of Portfolio Management.*
8. Shafer, G. (2021). Testing by betting: a strategy for statistical and scientific communication. *Journal of the Royal Statistical Society, Series A.*
9. Wang, R., Ramdas, A. (2022). False discovery rate control with e-values. *Journal of the Royal Statistical Society, Series B.*
10. Ramdas, A., Grünwald, P., Vovk, V., Shafer, G. (2023). Game-theoretic statistics and safe anytime-valid inference. *Statistical Science* 38(4).
11. Waudby-Smith, I., Ramdas, A. (2024). Estimating means of bounded random variables by betting. *Journal of the Royal Statistical Society, Series B.*
