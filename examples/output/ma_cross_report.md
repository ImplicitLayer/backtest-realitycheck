# Backtest reality check

**Verdict: FAIL**  _(only these checks; not proof of live profitability)_

- Fills: 112, bars: 4000, turnover: 20,647.15
- Costs assumed: fee 5 bps, slippage 2 bps, impact coef 1
- Final open position marked at 87.8634

## Findings

- **FAIL** The edge does not cover the assumed costs: net P&L is -8.24 (break-even cost is 3.84 bps per fill).
- **WARN** Not distinguishable from random timing of the same trades (p = 0.30): the P&L may be market drift or luck.

## P&L waterfall

| item | pnl |
|:---|---:|
| Gross P&L (fills as supplied) | 7.94 |
| Fees | -10.32 |
| Fixed slippage | -4.13 |
| Market impact | -1.73 |
| Net P&L | -8.24 |

## Cost tolerance

Break-even one-way cost: **3.84 bps** of every fill's notional (assumed fee + slippage: 7.00 bps).

| one_way_cost_bps | net_pnl |
|---:|---:|
| 0.00 | 7.94 |
| 1.17 | 5.53 |
| 2.33 | 3.12 |
| 3.50 | 0.71 |
| 4.67 | -1.70 |
| 5.83 | -4.11 |
| 7.00 | -6.52 |
| 8.17 | -8.93 |
| 9.33 | -11.33 |
| 10.50 | -13.74 |
| 11.67 | -16.15 |
| 12.83 | -18.56 |
| 14.00 | -20.97 |

## Execution delay

Each fill is moved `delay_bars` later and re-priced with the market move of the close series; all assumed costs are included.

| delay_bars | gross_pnl | net_pnl | fills_clipped |
|---:|---:|---:|---:|
| 0 | 7.94 | -8.24 | 0 |
| 1 | -0.80 | -16.99 | 0 |
| 2 | 11.98 | -4.24 | 0 |
| 3 | 8.95 | -7.37 | 0 |
| 5 | 11.86 | -4.34 | 0 |

## Participation (fill size / bar volume)

median 0.041%, 95th percentile 0.095%, max 0.127%

## Random-timing baseline

Original net P&L -8.24; beats 70.4% of 500 circularly shifted copies of the same trades (median shifted P&L -21.33); one-sided p = 0.297.

## What this does not tell you

Fill prices are taken from your backtest, then stressed with simple models. This is not a replay of an order book: queue position, partial fills, price reaction to your own orders beyond the square-root model, funding, borrow costs and exchange outages are not modelled. Passing these checks does not make a strategy profitable.
