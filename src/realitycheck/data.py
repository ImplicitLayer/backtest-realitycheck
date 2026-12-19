"""Input validation and small helpers for trades and bars.

Conventions
-----------
* ``trades``: one row per fill of the original backtest with columns
  ``timestamp``, ``side`` (buy/sell or +1/-1), ``price`` and ``size`` (> 0, in
  units of the base asset).
* ``bars``: OHLCV data indexed by the bar's *start* time.  Only ``close`` is
  mandatory; ``volume`` (base units) enables market impact and capacity checks.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRADE_COLUMNS = ("timestamp", "side", "price", "size")
BAR_PRICE_COLUMNS = ("open", "high", "low", "close")


class InputError(ValueError):
    """The trades or bars passed in are not in the expected format."""


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip().lower() for c in out.columns]
    return out


def _to_datetime(values, what: str) -> pd.Series:
    s = pd.Series(values).reset_index(drop=True)
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        raise InputError(
            f"{what}: numeric timestamps are ambiguous (seconds? milliseconds?). "
            "Pass ISO-8601 strings or datetimes."
        )
    try:
        out = pd.to_datetime(s)
    except (ValueError, TypeError) as exc:
        raise InputError(f"{what}: cannot parse timestamps ({exc}).") from exc
    if not pd.api.types.is_datetime64_any_dtype(out):
        raise InputError(f"{what}: mixed or unparseable timestamp types.")
    if out.isna().any():
        raise InputError(f"{what}: missing timestamps.")
    return out


def _float_column(series, name: str, *, positive: bool = False, non_negative: bool = False) -> np.ndarray:
    arr = pd.to_numeric(pd.Series(series), errors="coerce").to_numpy(dtype=float)
    bad = ~np.isfinite(arr)
    if bad.any():
        raise InputError(f"{name}: {int(bad.sum())} missing or non-finite value(s).")
    if positive and (arr <= 0).any():
        raise InputError(f"{name}: all values must be > 0.")
    if non_negative and (arr < 0).any():
        raise InputError(f"{name}: values must not be negative.")
    return arr


_SIDE_TEXT = {"buy": 1, "b": 1, "+1": 1, "1": 1, "sell": -1, "s": -1, "-1": -1}


def _parse_side(series: pd.Series) -> np.ndarray:
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        arr = series.to_numpy(dtype=float)
        if not np.isin(arr, (-1.0, 1.0)).all():
            raise InputError("side: numeric values must be +1 (buy) or -1 (sell).")
        return arr.astype(np.int8)
    out = np.empty(len(series), dtype=np.int8)
    for i, value in enumerate(series.tolist()):
        key = str(value).strip().lower()
        if key not in _SIDE_TEXT:
            raise InputError(f"side: unrecognised value {value!r} in row {i}; use buy/sell or +1/-1.")
        out[i] = _SIDE_TEXT[key]
    return out


def prepare_trades(trades: pd.DataFrame) -> pd.DataFrame:
    """Validate trades and return a clean frame sorted by time.

    Output columns: ``timestamp``, ``side`` (+1/-1), ``price``, ``size`` (> 0),
    ``signed_size`` (+ buy, - sell).
    """
    if not isinstance(trades, pd.DataFrame):
        raise InputError("trades must be a pandas DataFrame.")
    df = _normalise_columns(trades)
    missing = [c for c in TRADE_COLUMNS if c not in df.columns]
    if missing:
        raise InputError(f"trades: missing column(s) {missing}; expected {list(TRADE_COLUMNS)}.")
    if df.empty:
        raise InputError("trades: no rows.")

    timestamp = _to_datetime(df["timestamp"], "trades.timestamp")
    price = _float_column(df["price"], "trades.price", positive=True)
    size = _float_column(df["size"], "trades.size", positive=True)
    side = _parse_side(df["side"].reset_index(drop=True))

    out = pd.DataFrame(
        {
            "timestamp": timestamp,
            "side": side,
            "price": price,
            "size": size,
            "signed_size": side.astype(float) * size,
        }
    )
    return out.sort_values("timestamp", kind="stable").reset_index(drop=True)


def prepare_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Validate bars (DatetimeIndex or a ``timestamp`` column) and return a clean frame."""
    if not isinstance(bars, pd.DataFrame):
        raise InputError("bars must be a pandas DataFrame.")
    df = _normalise_columns(bars)
    if "timestamp" in df.columns:
        raw_index = df["timestamp"]
        df = df.drop(columns="timestamp")
    elif isinstance(df.index, pd.DatetimeIndex):
        raw_index = df.index
    else:
        raise InputError("bars: need a DatetimeIndex or a 'timestamp' column.")

    index = pd.DatetimeIndex(_to_datetime(raw_index, "bars.timestamp")).as_unit("ns")
    if "close" not in df.columns:
        raise InputError("bars: missing required column 'close'.")

    data = {}
    for col in BAR_PRICE_COLUMNS:
        if col in df.columns:
            data[col] = _float_column(df[col], f"bars.{col}", positive=True)
    if "volume" in df.columns:
        data["volume"] = _float_column(df["volume"], "bars.volume", non_negative=True)

    out = pd.DataFrame(data, index=index)
    if not index.is_monotonic_increasing:
        raise InputError("bars: timestamps must be sorted in increasing order.")
    if not index.is_unique:
        raise InputError("bars: duplicate timestamps.")
    if len(out) < 2:
        raise InputError("bars: need at least 2 bars.")
    return out


def locate_bars(trade_timestamps: pd.Series, bars_index: pd.DatetimeIndex) -> np.ndarray:
    """Index of the bar containing each fill (bar = [start, next start))."""
    t_idx = pd.DatetimeIndex(trade_timestamps)
    if (t_idx.tz is None) != (bars_index.tz is None):
        raise InputError("trades and bars must both be timezone-aware or both timezone-naive.")
    if t_idx.tz is not None:
        t_idx = t_idx.tz_convert(bars_index.tz)
    t_idx = t_idx.as_unit("ns")
    b_idx = bars_index.as_unit("ns")

    pos = b_idx.searchsorted(t_idx, side="right") - 1
    n_early = int((pos < 0).sum())
    if n_early:
        raise InputError(f"{n_early} trade(s) occur before the first bar.")

    step = pd.Series(b_idx).diff().median()
    n_late = int((t_idx >= b_idx[-1] + step).sum())
    if n_late:
        raise InputError(f"{n_late} trade(s) occur after the last bar.")
    return pos.astype(np.int64)


def trades_from_positions(positions: pd.Series, price: pd.Series) -> pd.DataFrame:
    """Turn a target-position series into fills.

    ``positions`` is the position (units of the base asset, negative = short)
    held after each bar's decision; the strategy starts flat.  Every change in
    position becomes one fill at ``price`` for that bar.
    """
    if not isinstance(positions.index, pd.DatetimeIndex):
        raise InputError("positions must be indexed by a DatetimeIndex.")
    if not positions.index.equals(price.index):
        raise InputError("positions and price must share the same index.")
    pos = _float_column(positions, "positions")
    px = _float_column(price, "price", positive=True)
    delta = pos - np.concatenate([[0.0], pos[:-1]])
    mask = np.abs(delta) > 1e-12
    return pd.DataFrame(
        {
            "timestamp": positions.index[mask],
            "side": np.where(delta[mask] > 0, "buy", "sell"),
            "price": px[mask],
            "size": np.abs(delta[mask]),
        }
    ).reset_index(drop=True)
