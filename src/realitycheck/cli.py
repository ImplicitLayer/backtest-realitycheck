"""Command line interface: ``realitycheck trades.csv --bars bars.csv --fee-bps 5 ...``"""
from __future__ import annotations

import argparse
import sys

import pandas as pd

from .data import InputError
from .engine import CostModel
from .report import run_checks


def _parse_delays(text: str) -> list[int]:
    try:
        values = [int(x) for x in text.split(",") if x.strip() != ""]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("delays must be comma-separated integers, e.g. 0,1,2,5") from exc
    if not values or min(values) < 0:
        raise argparse.ArgumentTypeError("delays must be non-negative integers")
    return values


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="realitycheck",
        description="Stress-test the execution assumptions of a backtest.",
    )
    p.add_argument("trades", help="CSV with columns timestamp,side,price,size")
    p.add_argument("--bars", help="CSV with timestamp,close[,open,high,low,volume] (enables delay, "
                                  "impact, capacity and random-timing checks)")
    p.add_argument("--fee-bps", type=float, default=0.0, help="fee per fill, bps of notional")
    p.add_argument("--slippage-bps", type=float, default=0.0, help="fixed adverse slippage per fill, bps")
    p.add_argument("--impact-coef", type=float, default=0.0,
                   help="square-root impact coefficient Y (needs volume); typical order of magnitude ~1")
    p.add_argument("--vol-window", type=int, default=20, help="bars used for the volatility estimate")
    p.add_argument("--delays", type=_parse_delays, default=[0, 1, 2, 3, 5],
                   help="comma-separated execution delays in bars (default 0,1,2,3,5)")
    p.add_argument("--random-runs", type=int, default=500, help="random-timing simulations")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--mark-price", type=float, help="price used to value a final open position "
                                                    "(default: last fill price)")
    p.add_argument("--out", help="write the Markdown report to this file")
    p.add_argument("--plot", help="write a summary figure (PNG) to this file")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        trades = pd.read_csv(args.trades)
        bars = pd.read_csv(args.bars) if args.bars else None
        model = CostModel(args.fee_bps, args.slippage_bps, args.impact_coef, args.vol_window)
        report = run_checks(
            trades, bars, model,
            delays=args.delays, random_runs=args.random_runs, seed=args.seed,
            mark_price=args.mark_price,
        )
    except (InputError, OSError, pd.errors.ParserError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    text = report.to_markdown()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)
    if args.plot:
        try:
            report.plot(args.plot)
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    return 1 if report.verdict == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
