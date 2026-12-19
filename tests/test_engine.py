"""Engine tests: every expected number below was worked out by hand."""
import numpy as np
import pytest

from realitycheck import CostModel, Fills, apply_costs, breakeven_cost_bps, prepare_bars, prepare_trades, raw_pnl
from realitycheck.data import InputError, locate_bars
from realitycheck.engine import cost_curve, delay_fills, rolling_sigma

from conftest import make_bars, make_trades


def round_trip():
    # buy 1 @ 100, sell 1 @ 110
    tr = prepare_trades(make_trades([(0, "buy", 100.0, 1.0), (1, "sell", 110.0, 1.0)]))
    return Fills.from_trades(tr)


def test_raw_pnl_round_trip():
    assert raw_pnl(round_trip()) == pytest.approx(10.0)


def test_short_round_trip():
    tr = prepare_trades(make_trades([(0, "sell", 110.0, 2.0), (1, "buy", 100.0, 2.0)]))
    assert raw_pnl(Fills.from_trades(tr)) == pytest.approx(20.0)


def test_open_position_marked():
    tr = prepare_trades(make_trades([(0, "buy", 100.0, 2.0)]))
    f = Fills.from_trades(tr)
    assert raw_pnl(f, mark_price=105.0) == pytest.approx(10.0)
    assert raw_pnl(f) == pytest.approx(0.0)  # default mark = last fill price


def test_fee_only():
    # fees: 10bps * 100 + 10bps * 110 = 0.21
    r = apply_costs(round_trip(), CostModel(fee_bps=10))
    assert r.fees == pytest.approx(0.21)
    assert r.net_pnl == pytest.approx(9.79)


def test_slippage_only():
    # 1% adverse: buy at 101, sell at 108.9 -> 7.9
    r = apply_costs(round_trip(), CostModel(slippage_bps=100))
    assert r.net_pnl == pytest.approx(7.9)
    assert r.fixed_slippage == pytest.approx(2.1)  # 1% of notional 210


def test_waterfall_adds_up_exactly():
    r = apply_costs(round_trip(), CostModel(fee_bps=7, slippage_bps=13))
    assert r.gross_pnl - r.fees - r.fixed_slippage - r.impact == pytest.approx(r.net_pnl)


def test_breakeven_drives_net_pnl_to_zero():
    f = round_trip()
    be = breakeven_cost_bps(f)
    assert be == pytest.approx(10.0 / 210.0 / 1e-4)
    assert apply_costs(f, CostModel(slippage_bps=be)).net_pnl == pytest.approx(0.0, abs=1e-9)


def test_breakeven_negative_when_losing():
    tr = prepare_trades(make_trades([(0, "buy", 110.0, 1.0), (1, "sell", 100.0, 1.0)]))
    assert breakeven_cost_bps(Fills.from_trades(tr)) < 0


def test_cost_curve_is_linear_and_decreasing():
    cc = cost_curve(round_trip(), [0, 10, 20])
    assert cc["net_pnl"].is_monotonic_decreasing
    assert cc["net_pnl"].iloc[0] == pytest.approx(10.0)
    assert np.diff(cc["net_pnl"], 2) == pytest.approx(0.0, abs=1e-9)


def test_delay_reprices_with_market_move():
    bars = prepare_bars(make_bars([100, 110, 100, 110, 100, 110]))
    tr = prepare_trades(make_trades([(0, "buy", 100.0, 1.0), (1, "sell", 110.0, 1.0)]))
    f = Fills.from_trades(tr, locate_bars(tr["timestamp"], bars.index))
    ref = bars["close"].to_numpy()
    assert raw_pnl(f) == pytest.approx(10.0)
    delayed, clipped = delay_fills(f, ref, 1)
    assert clipped == 0
    assert raw_pnl(delayed, mark_price=110.0) == pytest.approx(-10.0)  # buy 110, sell 100


def test_delay_clips_at_last_bar():
    bars = prepare_bars(make_bars([100, 101, 102]))
    tr = prepare_trades(make_trades([(2, "buy", 102.0, 1.0)]))
    f = Fills.from_trades(tr, locate_bars(tr["timestamp"], bars.index))
    delayed, clipped = delay_fills(f, bars["close"].to_numpy(), 2)
    assert clipped == 1
    assert delayed.bar_idx[0] == 2 and delayed.price[0] == pytest.approx(102.0)


def test_negative_or_fractional_delay_rejected():
    bars = prepare_bars(make_bars([100, 101, 102]))
    tr = prepare_trades(make_trades([(0, "buy", 100.0, 1.0)]))
    f = Fills.from_trades(tr, locate_bars(tr["timestamp"], bars.index))
    with pytest.raises(InputError):
        delay_fills(f, bars["close"].to_numpy(), -1)
    with pytest.raises(InputError):
        delay_fills(f, bars["close"].to_numpy(), 1.5)


def test_impact_follows_square_root_law():
    rng = np.random.default_rng(0)
    bars = prepare_bars(make_bars(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 60))), volume=10_000.0))
    model = CostModel(impact_coef=1.0)

    def impact_per_notional(size):
        tr = prepare_trades(make_trades([(40, "buy", 100.0, size)]))
        f = Fills.from_trades(tr, locate_bars(tr["timestamp"], bars.index))
        r = apply_costs(f, model, bars)
        return r.impact / f.notional.sum()

    small, big = impact_per_notional(10.0), impact_per_notional(40.0)  # 4x size
    assert big / small == pytest.approx(2.0)
    assert small > 0


def test_impact_requires_volume():
    bars = prepare_bars(make_bars([100, 101, 102, 103], volume=None))
    tr = prepare_trades(make_trades([(1, "buy", 101.0, 1.0)]))
    f = Fills.from_trades(tr, locate_bars(tr["timestamp"], bars.index))
    with pytest.raises(InputError):
        apply_costs(f, CostModel(impact_coef=1.0), bars)


def test_rolling_sigma_does_not_see_the_current_bar():
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 80)))
    altered = close.copy()
    altered[50] *= 1.5
    a, b = rolling_sigma(close, 20), rolling_sigma(altered, 20)
    assert a[50] == pytest.approx(b[50])
    assert a[51] != pytest.approx(b[51])


def test_cost_model_rejects_negative():
    with pytest.raises(InputError):
        CostModel(fee_bps=-1)
    with pytest.raises(InputError):
        CostModel(vol_window=1)
