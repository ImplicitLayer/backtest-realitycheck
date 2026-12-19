import numpy as np
import pandas as pd
import pytest

from realitycheck import InputError, prepare_bars, prepare_trades, trades_from_positions
from realitycheck.data import locate_bars

from conftest import make_bars, make_trades


def test_trades_are_sorted_and_signed():
    df = pd.DataFrame(
        {"Timestamp": ["2024-01-01 02:00", "2024-01-01 01:00"], "SIDE": ["SELL", "Buy"],
         "Price": [110, 100], "Size": [1, 1]}
    )
    out = prepare_trades(df)
    assert out["side"].tolist() == [1, -1]
    assert out["signed_size"].tolist() == [1.0, -1.0]


@pytest.mark.parametrize("bad", [
    {"size": [0.0, 1.0]},
    {"size": [-1.0, 1.0]},
    {"price": [np.nan, 1.0]},
    {"price": [0.0, 1.0]},
    {"side": ["buy", "hold"]},
])
def test_bad_trades_rejected(bad):
    base = {"timestamp": ["2024-01-01 00:00", "2024-01-01 01:00"], "side": ["buy", "sell"],
            "price": [100.0, 101.0], "size": [1.0, 1.0]}
    base.update(bad)
    with pytest.raises(InputError):
        prepare_trades(pd.DataFrame(base))


def test_missing_column_and_empty_rejected():
    with pytest.raises(InputError, match="missing column"):
        prepare_trades(pd.DataFrame({"timestamp": ["2024-01-01"], "price": [1.0]}))
    with pytest.raises(InputError):
        prepare_trades(pd.DataFrame(columns=["timestamp", "side", "price", "size"]))


def test_numeric_timestamps_are_refused_not_guessed():
    df = pd.DataFrame({"timestamp": [1700000000, 1700000060], "side": ["buy", "sell"],
                       "price": [1.0, 1.0], "size": [1.0, 1.0]})
    with pytest.raises(InputError, match="ambiguous"):
        prepare_trades(df)


def test_bars_validation():
    with pytest.raises(InputError):
        prepare_bars(pd.DataFrame({"close": [1.0, 2.0]}))  # no datetime index
    idx = pd.date_range("2024-01-01", periods=3, freq="h")
    with pytest.raises(InputError, match="close"):
        prepare_bars(pd.DataFrame({"open": [1.0, 2.0, 3.0]}, index=idx))
    with pytest.raises(InputError, match="sorted"):
        prepare_bars(pd.DataFrame({"close": [1.0, 2.0, 3.0]}, index=idx[::-1]))
    dup = idx.insert(1, idx[0])
    with pytest.raises(InputError):
        prepare_bars(pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0]}, index=dup))


def test_locate_bars_assigns_trade_to_containing_bar():
    bars = prepare_bars(make_bars([100, 101, 102, 103]))
    ts = pd.Series(pd.to_datetime(["2024-01-01 00:00", "2024-01-01 01:30", "2024-01-01 03:59"]))
    assert locate_bars(ts, bars.index).tolist() == [0, 1, 3]


def test_trades_outside_bars_rejected():
    bars = prepare_bars(make_bars([100, 101, 102, 103]))
    with pytest.raises(InputError, match="before the first"):
        locate_bars(pd.Series(pd.to_datetime(["2023-12-31 23:00"])), bars.index)
    with pytest.raises(InputError, match="after the last"):
        locate_bars(pd.Series(pd.to_datetime(["2024-01-01 04:00"])), bars.index)


def test_timezone_mismatch_rejected():
    bars = prepare_bars(make_bars([100, 101, 102]))
    ts = pd.Series(pd.to_datetime(["2024-01-01 01:00"]).tz_localize("UTC"))
    with pytest.raises(InputError, match="timezone"):
        locate_bars(ts, bars.index)


def test_trades_from_positions():
    idx = pd.date_range("2024-01-01", periods=4, freq="h")
    pos = pd.Series([0.0, 1.0, 1.0, 0.0], index=idx)
    px = pd.Series([100.0, 101.0, 102.0, 103.0], index=idx)
    t = trades_from_positions(pos, px)
    assert t["side"].tolist() == ["buy", "sell"]
    assert t["price"].tolist() == [101.0, 103.0]
    assert t["size"].tolist() == [1.0, 1.0]
