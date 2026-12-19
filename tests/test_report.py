import numpy as np
import pytest

from realitycheck import CostModel, run_checks

from conftest import make_bars, make_trades


def levels(report):
    return {(f.level, f.text) for f in report.flags}


def test_lookahead_strategy_is_caught_by_one_bar_delay(alternating_lookahead):
    bars, trades = alternating_lookahead
    r = run_checks(trades, bars, CostModel(), delays=[0, 1], random_runs=50)
    dc = r.delay_curve.set_index("delay_bars")
    assert dc.loc[0, "gross_pnl"] == pytest.approx(190.0)   # worked out by hand
    assert dc.loc[1, "gross_pnl"] == pytest.approx(-180.0)  # worked out by hand
    assert r.verdict == "FAIL"
    assert any(f.level == "FAIL" and "one-bar" in f.text for f in r.flags)


def test_random_timing_detects_timed_strategy(lookahead_random_walk):
    bars, trades = lookahead_random_walk
    r = run_checks(trades, bars, CostModel(), random_runs=500, seed=3)
    assert r.random_timing.p_value < 0.01
    assert r.random_timing.percentile > 99


def test_random_timing_is_reproducible(lookahead_random_walk):
    bars, trades = lookahead_random_walk
    a = run_checks(trades, bars, random_runs=60, seed=5).random_timing
    b = run_checks(trades, bars, random_runs=60, seed=5).random_timing
    assert np.array_equal(a.simulated_pnl, b.simulated_pnl)


def test_losing_fills_fail_immediately():
    trades = make_trades([(0, "buy", 110.0, 1.0), (1, "sell", 100.0, 1.0)])
    r = run_checks(trades)
    assert r.verdict == "FAIL"
    assert any("before any cost" in f.text for f in r.flags)


def test_edge_eaten_by_costs_fails():
    # gross +10 on 210 notional -> break-even ~476 bps; assume 500
    trades = make_trades([(0, "buy", 100.0, 1.0), (1, "sell", 110.0, 1.0)])
    r = run_checks(trades, model=CostModel(slippage_bps=500))
    assert r.verdict == "FAIL"
    assert r.costs.net_pnl < 0


def test_thin_margin_warns_but_does_not_fail():
    trades = make_trades([(0, "buy", 100.0, 1.0), (1, "sell", 110.0, 1.0)])
    r = run_checks(trades, model=CostModel(slippage_bps=300))  # break-even 476 < 2 x 300
    assert r.verdict == "WARNING"
    assert r.costs.net_pnl > 0


def test_no_bars_is_reported_not_silently_skipped():
    trades = make_trades([(0, "buy", 100.0, 1.0), (1, "sell", 110.0, 1.0)])
    r = run_checks(trades, model=CostModel(fee_bps=1))
    assert r.delay_curve is None and r.random_timing is None
    assert any("No bars" in f.text for f in r.flags)


def test_capacity_warning_on_large_fill():
    closes = 100 + np.arange(30.0)
    bars = make_bars(closes, volume=100.0)
    trades = make_trades([(5, "buy", closes[5], 30.0), (20, "sell", closes[20], 30.0)])  # 30% of volume
    r = run_checks(trades, bars, CostModel(), random_runs=20)
    assert any(f.level == "WARN" and "Capacity" in f.text for f in r.flags)


def test_zero_volume_fill_is_flagged():
    closes = 100 + np.arange(30.0)
    bars = make_bars(closes, volume=100.0)
    bars.iloc[5, bars.columns.get_loc("volume")] = 0.0
    trades = make_trades([(5, "buy", closes[5], 1.0), (20, "sell", closes[20], 1.0)])
    r = run_checks(trades, bars, CostModel(), random_runs=20)
    assert any("zero volume" in f.text for f in r.flags)


def test_markdown_and_plot_render(alternating_lookahead, tmp_path):
    bars, trades = alternating_lookahead
    r = run_checks(trades, bars, CostModel(fee_bps=5, slippage_bps=2), random_runs=30)
    md = r.to_markdown()
    for heading in ("Verdict", "P&L waterfall", "Cost tolerance", "Execution delay",
                    "Random-timing baseline", "What this does not tell you"):
        assert heading in md
    out = tmp_path / "r.png"
    r.plot(str(out))
    assert out.stat().st_size > 1000
