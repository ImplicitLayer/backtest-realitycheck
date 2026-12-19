"""Three synthetic strategies run through realitycheck.

Run from the repository root:  python examples/demo.py

All data is simulated, so the "market" is exactly known:
  * `ma_cross`   - moving-average crossover on a pure random walk (no edge exists)
  * `lookahead`  - a strategy that peeks at the next bar (the classic backtest bug)
  * `mean_rev`   - mean reversion on a mean-reverting (Ornstein-Uhlenbeck) price,
                   where a real but modest edge exists by construction

Fills are at the close of the signal bar, i.e. the optimistic same-bar assumption
most simple backtests make.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from realitycheck import CostModel, run_checks, trades_from_positions

OUT = os.path.join(os.path.dirname(__file__), "output")
N = 4000


def make_bars(close: np.ndarray, rng: np.random.Generator) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=len(close), freq="h")
    volume = rng.lognormal(mean=np.log(5000), sigma=0.5, size=len(close))
    return pd.DataFrame({"close": close, "volume": volume}, index=idx)


def random_walk(rng: np.random.Generator) -> np.ndarray:
    return 100 * np.exp(np.cumsum(rng.normal(0, 0.004, N)))


def ou_price(rng: np.random.Generator) -> np.ndarray:
    x = np.zeros(N)
    for t in range(1, N):
        x[t] = x[t - 1] - 0.05 * x[t - 1] + 0.006 * rng.normal()
    return 100 * np.exp(x)


def ma_cross(bars: pd.DataFrame) -> pd.Series:
    c = bars["close"]
    fast, slow = c.rolling(10).mean(), c.rolling(50).mean()
    pos = np.where(fast > slow, 1.0, -1.0)
    pos[slow.isna().to_numpy()] = 0.0
    return pd.Series(pos, index=bars.index)


def lookahead(bars: pd.DataFrame) -> pd.Series:
    c = bars["close"].to_numpy()
    return pd.Series(np.sign(np.diff(c, append=c[-1])), index=bars.index)


def mean_rev(bars: pd.DataFrame) -> pd.Series:
    c = bars["close"]
    z = (c - c.rolling(50).mean()) / c.rolling(50).std()
    pos = np.where(z < -1.5, 1.0, np.where(z > 1.5, -1.0, 0.0))
    pos = pd.Series(pos, index=bars.index).where(z.notna(), 0.0)
    # hold until the z-score crosses back through zero
    held, cur = [], 0.0
    for p, zz in zip(pos.to_numpy(), z.fillna(0).to_numpy()):
        if p != 0.0:
            cur = p
        elif (cur > 0 and zz >= 0) or (cur < 0 and zz <= 0):
            cur = 0.0
        held.append(cur)
    return pd.Series(held, index=bars.index)


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    model = CostModel(fee_bps=5.0, slippage_bps=2.0, impact_coef=1.0)
    rng = np.random.default_rng(2024)

    cases = {
        "ma_cross": (make_bars(random_walk(rng), rng), ma_cross),
        "lookahead": (make_bars(random_walk(rng), rng), lookahead),
        "mean_rev": (make_bars(ou_price(rng), rng), mean_rev),
    }
    print(f"{'strategy':<10} {'fills':>6} {'gross':>10} {'net':>10} {'break-even bps':>15}  verdict")
    for name, (bars, strategy) in cases.items():
        trades = trades_from_positions(strategy(bars), bars["close"])
        bars.reset_index(names="timestamp").to_csv(f"{OUT}/{name}_bars.csv", index=False)
        trades.to_csv(f"{OUT}/{name}_trades.csv", index=False)
        report = run_checks(trades, bars, model, delays=[0, 1, 2, 3, 5], random_runs=500, seed=1)
        with open(f"{OUT}/{name}_report.md", "w", encoding="utf-8") as fh:
            fh.write(report.to_markdown())
        report.plot(f"{OUT}/{name}.png")
        print(f"{name:<10} {report.n_fills:>6} {report.gross_pnl:>10,.1f} {report.costs.net_pnl:>10,.1f} "
              f"{report.breakeven_bps:>15.2f}  {report.verdict}")


if __name__ == "__main__":
    main()
