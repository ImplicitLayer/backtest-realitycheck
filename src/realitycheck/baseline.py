"""Random-timing baseline: is the result better than the same trades at random times?

The fills are circularly shifted along the time axis by a random number of
bars.  Side, size, number of trades, spacing between them and the final
position are preserved; only the alignment with the price path is destroyed.
Every variant (including the original) is re-priced at the bar close and
charged the same costs, so the comparison is like for like.

Reading the result: a high p-value means "the P&L is not distinguishable from
the same exposure traded at random moments" - typical of long-only strategies
in a trending market, or of strategies with too few trades to tell.  A low
p-value does NOT prove an edge (see README): it only says timing mattered.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from .engine import CostModel, Fills, apply_costs, rolling_sigma


@dataclass(frozen=True)
class RandomTimingResult:
    original_pnl: float
    simulated_pnl: np.ndarray
    p_value: float
    percentile: float

    @property
    def n_runs(self) -> int:
        return int(len(self.simulated_pnl))


def random_timing_test(
    fills: Fills,
    bars: pd.DataFrame,
    model: CostModel,
    mark_price: float,
    n_runs: int = 500,
    seed: int | None = 0,
) -> RandomTimingResult:
    if fills.bar_idx is None:
        raise ValueError("random_timing_test needs fills located on bars.")
    if n_runs < 1:
        raise ValueError("n_runs must be >= 1.")

    n = len(bars)
    close = bars["close"].to_numpy(dtype=float)
    sigma = rolling_sigma(close, model.vol_window) if model.impact_coef > 0 else None

    def pnl_at(idx: np.ndarray) -> float:
        f = replace(fills, price=close[idx], bar_idx=idx)
        return apply_costs(f, model, bars, mark_price, sigma=sigma).net_pnl

    original = pnl_at(fills.bar_idx)
    rng = np.random.default_rng(seed)
    shifts = rng.integers(1, n, size=n_runs)
    sims = np.array([pnl_at((fills.bar_idx + int(k)) % n) for k in shifts])

    p_value = float((1 + np.sum(sims >= original)) / (n_runs + 1))
    percentile = float(np.mean(sims < original) * 100.0)
    return RandomTimingResult(original, sims, p_value, percentile)
