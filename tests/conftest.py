import numpy as np
import pandas as pd
import pytest

from realitycheck import trades_from_positions


def make_bars(closes, volume=1000.0, start="2024-01-01", freq="h"):
    idx = pd.date_range(start, periods=len(closes), freq=freq)
    df = pd.DataFrame({"close": np.asarray(closes, dtype=float)}, index=idx)
    if volume is not None:
        df["volume"] = volume
    return df


def make_trades(rows, start="2024-01-01", freq="h"):
    """rows: list of (bar_index, side, price, size)."""
    base = pd.Timestamp(start)
    step = pd.Timedelta(freq if freq[0].isdigit() else "1" + freq)
    return pd.DataFrame(
        [(base + i * step, side, price, size) for i, side, price, size in rows],
        columns=["timestamp", "side", "price", "size"],
    )


@pytest.fixture
def alternating_lookahead():
    """Closes alternate 100/110; the strategy 'knows' the next bar's direction."""
    closes = np.where(np.arange(20) % 2 == 0, 100.0, 110.0)
    bars = make_bars(closes)
    pos = pd.Series(np.sign(np.diff(closes, append=closes[-1])), index=bars.index)
    trades = trades_from_positions(pos, bars["close"])
    return bars, trades


@pytest.fixture
def lookahead_random_walk():
    rng = np.random.default_rng(11)
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.01, 300)))
    bars = make_bars(closes)
    pos = pd.Series(np.sign(np.diff(closes, append=closes[-1])), index=bars.index)
    return bars, trades_from_positions(pos, bars["close"])
