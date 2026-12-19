"""backtest-realitycheck: stress-test the execution assumptions of a backtest."""
from .baseline import RandomTimingResult, random_timing_test
from .data import InputError, prepare_bars, prepare_trades, trades_from_positions
from .engine import CostModel, Fills, apply_costs, breakeven_cost_bps, raw_pnl
from .report import Report, run_checks

__version__ = "0.1.0"

__all__ = [
    "CostModel",
    "Fills",
    "InputError",
    "RandomTimingResult",
    "Report",
    "apply_costs",
    "breakeven_cost_bps",
    "prepare_bars",
    "prepare_trades",
    "random_timing_test",
    "raw_pnl",
    "run_checks",
    "trades_from_positions",
]
