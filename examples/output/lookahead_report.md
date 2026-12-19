# Backtest reality check

**Verdict: FAIL**  _(only these checks; not proof of live profitability)_

- Fills: 1969, bars: 4000, turnover: 488,466.40
- Costs assumed: fee 5 bps, slippage 2 bps, impact coef 1
- Final open position marked at 147.5405

## Findings

- **FAIL** The edge disappears with a one-bar execution delay (gross P&L <= 0): the strategy probably trades on information it could not have had in time (look-ahead) or on same-bar fills.
- **NOTE** With long delays some fills fall past the last bar and are executed on the last bar.

## P&L waterfall

| item | pnl |
|:---|---:|
| Gross P&L (fills as supplied) | 1,554.92 |
| Fees | -244.23 |
| Fixed slippage | -97.69 |
| Market impact | -39.03 |
| Net P&L | 1,173.96 |

## Cost tolerance

Break-even one-way cost: **31.83 bps** of every fill's notional (assumed fee + slippage: 7.00 bps).

| one_way_cost_bps | net_pnl |
|---:|---:|
| 0.00 | 1,554.92 |
| 3.98 | 1,360.55 |
| 7.96 | 1,166.19 |
| 11.94 | 971.82 |
| 15.92 | 777.46 |
| 19.90 | 583.09 |
| 23.87 | 388.73 |
| 27.85 | 194.37 |
| 31.83 | 0.00 |
| 35.81 | -194.36 |
| 39.79 | -388.73 |
| 43.77 | -583.10 |
| 47.75 | -777.46 |

## Execution delay

Each fill is moved `delay_bars` later and re-priced with the market move of the close series; all assumed costs are included.

| delay_bars | gross_pnl | net_pnl | fills_clipped |
|---:|---:|---:|---:|
| 0 | 1,554.92 | 1,173.96 | 0 |
| 1 | -5.79 | -386.60 | 1 |
| 2 | 27.90 | -353.09 | 1 |
| 3 | 43.90 | -337.45 | 1 |
| 5 | 15.38 | -365.71 | 1 |

## Participation (fill size / bar volume)

median 0.040%, 95th percentile 0.091%, max 0.206%

## Random-timing baseline

Original net P&L 1,173.96; beats 100.0% of 500 circularly shifted copies of the same trades (median shifted P&L -389.97); one-sided p = 0.002.

## What this does not tell you

Fill prices are taken from your backtest, then stressed with simple models. This is not a replay of an order book: queue position, partial fills, price reaction to your own orders beyond the square-root model, funding, borrow costs and exchange outages are not modelled. Passing these checks does not make a strategy profitable.
