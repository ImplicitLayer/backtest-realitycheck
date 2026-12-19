"""PnL accounting and execution-cost scenarios.

All scenarios transform the *fills* of the original backtest and recompute PnL
with one consistent formula, so numbers are comparable across scenarios::

    PnL = -sum(signed_size * price) + final_position * mark_price - fees

``signed_size`` is positive for buys and negative for sells.  Costs are added
on top of the fill prices supplied by the user.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from .data import InputError

BPS = 1e-4


@dataclass(frozen=True)
class CostModel:
    """Execution costs applied on top of the supplied fill prices.

    fee_bps         proportional fee on executed notional, per fill
    slippage_bps    fixed adverse price move per fill (buys pay more, sells receive less)
    impact_coef     Y in  impact = Y * sigma * sqrt(size / bar_volume)  (0 disables)
    vol_window      bars used to estimate sigma (std of past log returns)
    """

    fee_bps: float = 0.0
    slippage_bps: float = 0.0
    impact_coef: float = 0.0
    vol_window: int = 20

    def __post_init__(self) -> None:
        for name in ("fee_bps", "slippage_bps", "impact_coef"):
            value = getattr(self, name)
            if not np.isfinite(value) or value < 0:
                raise InputError(f"{name} must be a non-negative number.")
        if self.vol_window < 2:
            raise InputError("vol_window must be at least 2.")


@dataclass(frozen=True)
class Fills:
    timestamp: pd.Series
    signed_size: np.ndarray
    price: np.ndarray
    bar_idx: np.ndarray | None = None

    @classmethod
    def from_trades(cls, trades: pd.DataFrame, bar_idx: np.ndarray | None = None) -> "Fills":
        return cls(
            trades["timestamp"].reset_index(drop=True),
            trades["signed_size"].to_numpy(dtype=float),
            trades["price"].to_numpy(dtype=float),
            bar_idx,
        )

    def __len__(self) -> int:
        return len(self.signed_size)

    @property
    def size(self) -> np.ndarray:
        return np.abs(self.signed_size)

    @property
    def side(self) -> np.ndarray:
        return np.sign(self.signed_size)

    @property
    def notional(self) -> np.ndarray:
        return self.size * self.price

    @property
    def turnover(self) -> float:
        return float(self.notional.sum())

    @property
    def final_position(self) -> float:
        return float(self.signed_size.sum())

    def default_mark(self) -> float:
        return float(self.price[-1])


@dataclass(frozen=True)
class CostResult:
    gross_pnl: float
    net_pnl: float
    fees: float
    fixed_slippage: float
    impact: float
    exec_price: np.ndarray


def raw_pnl(fills: Fills, mark_price: float | None = None) -> float:
    """PnL of the fills exactly as supplied (no costs added)."""
    mark = fills.default_mark() if mark_price is None else float(mark_price)
    return float(-(fills.signed_size * fills.price).sum() + fills.final_position * mark)


def rolling_sigma(close: np.ndarray, window: int) -> np.ndarray:
    """Per-bar volatility known *before* each bar: std of the previous ``window`` log returns.

    Bars without enough history fall back to the full-sample std (this only
    affects the first few bars and is used for cost estimation, not signals).
    """
    logret = np.diff(np.log(close), prepend=np.nan)
    s = (
        pd.Series(logret)
        .rolling(window, min_periods=max(2, window // 2))
        .std()
        .shift(1)
        .to_numpy()
    )
    tail = logret[1:]
    fallback = float(np.std(tail, ddof=1)) if len(tail) > 2 else 0.0
    return np.where(np.isfinite(s), s, fallback)


def participation(fills: Fills, volume: np.ndarray) -> np.ndarray:
    """Fill size divided by the volume of its bar (inf where the bar has no volume)."""
    vol = volume[fills.bar_idx]
    out = np.full(len(fills), np.inf)
    ok = vol > 0
    out[ok] = fills.size[ok] / vol[ok]
    return out


def apply_costs(
    fills: Fills,
    model: CostModel,
    bars: pd.DataFrame | None = None,
    mark_price: float | None = None,
    sigma: np.ndarray | None = None,
) -> CostResult:
    """Re-price the fills with costs and return the resulting PnL and cost breakdown.

    ``sigma`` optionally supplies a precomputed per-bar volatility array
    (see :func:`rolling_sigma`) so repeated calls do not recompute it.
    """
    n = len(fills)
    fixed = np.full(n, model.slippage_bps * BPS)

    if model.impact_coef > 0:
        if bars is None or "volume" not in bars.columns or fills.bar_idx is None:
            raise InputError("impact_coef > 0 needs bars with a 'volume' column.")
        if sigma is None:
            sigma = rolling_sigma(bars["close"].to_numpy(dtype=float), model.vol_window)
        part = np.minimum(participation(fills, bars["volume"].to_numpy(dtype=float)), 1.0)
        impact = model.impact_coef * sigma[fills.bar_idx] * np.sqrt(part)
    else:
        impact = np.zeros(n)

    exec_price = fills.price * (1.0 + fills.side * (fixed + impact))
    fees = model.fee_bps * BPS * fills.size * exec_price
    mark = fills.default_mark() if mark_price is None else float(mark_price)
    net = -(fills.signed_size * exec_price).sum() + fills.final_position * mark - fees.sum()

    return CostResult(
        gross_pnl=raw_pnl(fills, mark_price),
        net_pnl=float(net),
        fees=float(fees.sum()),
        fixed_slippage=float((fills.notional * fixed).sum()),
        impact=float((fills.notional * impact).sum()),
        exec_price=exec_price,
    )


def delay_fills(fills: Fills, reference: np.ndarray, delay: int) -> tuple[Fills, int]:
    """Execute every fill ``delay`` bars later.

    The delayed fill price is the original price scaled by the market move of
    ``reference`` (e.g. the close series) between the original bar and the
    delayed bar.  Fills that would fall beyond the last bar are executed on the
    last bar; their number is returned.
    """
    if int(delay) != delay or delay < 0:
        raise InputError("delay must be a non-negative integer number of bars.")
    delay = int(delay)
    if delay == 0:
        return fills, 0
    if fills.bar_idx is None:
        raise InputError("delaying fills needs bars.")
    n = len(reference)
    target = np.minimum(fills.bar_idx + delay, n - 1)
    clipped = int(np.sum(fills.bar_idx + delay > n - 1))
    price = fills.price * reference[target] / reference[fills.bar_idx]
    return replace(fills, price=price, bar_idx=target), clipped


def breakeven_cost_bps(fills: Fills, mark_price: float | None = None) -> float:
    """One-way adverse cost (bps of every fill's notional) that drives PnL to zero.

    PnL is exactly linear in a per-fill adverse price move, so
    ``break_even = gross_pnl / turnover``.  Negative means the fills already lose money.
    """
    return raw_pnl(fills, mark_price) / fills.turnover / BPS


def cost_curve(fills: Fills, bps_values, mark_price: float | None = None) -> pd.DataFrame:
    rows = [
        (float(b), apply_costs(fills, CostModel(slippage_bps=float(b)), mark_price=mark_price).net_pnl)
        for b in bps_values
    ]
    return pd.DataFrame(rows, columns=["one_way_cost_bps", "net_pnl"])


def delay_curve(
    fills: Fills,
    bars: pd.DataFrame,
    delays,
    model: CostModel,
    price_field: str = "close",
    mark_price: float | None = None,
) -> pd.DataFrame:
    if price_field not in bars.columns:
        raise InputError(f"bars have no '{price_field}' column to measure the delay with.")
    reference = bars[price_field].to_numpy(dtype=float)
    rows = []
    for d in delays:
        delayed, clipped = delay_fills(fills, reference, int(d))
        gross = raw_pnl(delayed, mark_price)
        net = apply_costs(delayed, model, bars, mark_price).net_pnl
        rows.append((int(d), gross, net, clipped))
    return pd.DataFrame(rows, columns=["delay_bars", "gross_pnl", "net_pnl", "fills_clipped"])
