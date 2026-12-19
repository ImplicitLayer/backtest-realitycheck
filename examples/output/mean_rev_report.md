# Backtest reality check

**Verdict: NO RED FLAGS**  _(only these checks; not proof of live profitability)_

- Fills: 250, bars: 4000, turnover: 25,018.70
- Costs assumed: fee 5 bps, slippage 2 bps, impact coef 1
- Final open position marked at 99.7825

## Findings

- Nothing to report.

## P&L waterfall

| item | pnl |
|:---|---:|
| Gross P&L (fills as supplied) | 172.54 |
| Fees | -12.51 |
| Fixed slippage | -5.00 |
| Market impact | -2.19 |
| Net P&L | 152.84 |

## Cost tolerance

Break-even one-way cost: **68.97 bps** of every fill's notional (assumed fee + slippage: 7.00 bps).

| one_way_cost_bps | net_pnl |
|---:|---:|
| 0.00 | 172.54 |
| 8.62 | 150.97 |
| 17.24 | 129.41 |
| 25.86 | 107.84 |
| 34.48 | 86.27 |
| 43.10 | 64.70 |
| 51.72 | 43.14 |
| 60.34 | 21.57 |
| 68.97 | 0.00 |
| 77.59 | -21.57 |
| 86.21 | -43.14 |
| 94.83 | -64.70 |
| 103.45 | -86.27 |

## Execution delay

Each fill is moved `delay_bars` later and re-priced with the market move of the close series; all assumed costs are included.

| delay_bars | gross_pnl | net_pnl | fills_clipped |
|---:|---:|---:|---:|
| 0 | 172.54 | 152.84 | 0 |
| 1 | 182.36 | 162.57 | 0 |
| 2 | 166.61 | 146.84 | 0 |
| 3 | 158.21 | 138.41 | 0 |
| 5 | 146.40 | 126.63 | 0 |

## Participation (fill size / bar volume)

median 0.020%, 95th percentile 0.042%, max 0.071%

## Random-timing baseline

Original net P&L 152.84; beats 100.0% of 500 circularly shifted copies of the same trades (median shifted P&L -22.28); one-sided p = 0.002.

## What this does not tell you

Fill prices are taken from your backtest, then stressed with simple models. This is not a replay of an order book: queue position, partial fills, price reaction to your own orders beyond the square-root model, funding, borrow costs and exchange outages are not modelled. Passing these checks does not make a strategy profitable.
