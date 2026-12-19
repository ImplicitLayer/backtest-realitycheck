"""Run all checks and turn the result into flags, a verdict and a readable report."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
import pandas as pd

from .baseline import RandomTimingResult, random_timing_test
from .data import locate_bars, prepare_bars, prepare_trades
from .engine import (
    BPS,
    CostModel,
    CostResult,
    Fills,
    apply_costs,
    breakeven_cost_bps,
    cost_curve,
    delay_curve,
    participation,
    raw_pnl,
)

FAIL, WARN, NOTE = "FAIL", "WARN", "NOTE"


@dataclass(frozen=True)
class Flag:
    level: str
    text: str


@dataclass
class Report:
    n_fills: int
    n_bars: int | None
    turnover: float
    mark_price: float
    model: CostModel
    gross_pnl: float
    costs: CostResult
    breakeven_bps: float
    assumed_bps: float
    cost_curve: pd.DataFrame
    delay_curve: pd.DataFrame | None
    participation: np.ndarray | None
    random_timing: RandomTimingResult | None
    flags: list[Flag] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        levels = {f.level for f in self.flags}
        if FAIL in levels:
            return "FAIL"
        if WARN in levels:
            return "WARNING"
        return "NO RED FLAGS"

    @property
    def waterfall(self) -> pd.DataFrame:
        c = self.costs
        rows = [
            ("Gross P&L (fills as supplied)", c.gross_pnl),
            ("Fees", -c.fees),
            ("Fixed slippage", -c.fixed_slippage),
            ("Market impact", -c.impact),
            ("Net P&L", c.net_pnl),
        ]
        return pd.DataFrame(rows, columns=["item", "pnl"])

    def to_markdown(self) -> str:
        return render_markdown(self)

    def plot(self, path: str) -> None:
        render_plot(self, path)


def run_checks(
    trades: pd.DataFrame,
    bars: pd.DataFrame | None = None,
    model: CostModel | None = None,
    delays: Sequence[int] = (0, 1, 2, 3, 5),
    random_runs: int = 500,
    seed: int | None = 0,
    mark_price: float | None = None,
    cost_grid_bps: Sequence[float] | None = None,
) -> Report:
    """Stress-test the execution assumptions behind a list of backtest fills."""
    model = model or CostModel()
    tr = prepare_trades(trades)
    bar_df = prepare_bars(bars) if bars is not None else None
    bar_idx = locate_bars(tr["timestamp"], bar_df.index) if bar_df is not None else None
    fills = Fills.from_trades(tr, bar_idx)

    mark = fills.default_mark() if mark_price is None else float(mark_price)
    costs = apply_costs(fills, model, bar_df, mark)
    gross = raw_pnl(fills, mark)
    breakeven = breakeven_cost_bps(fills, mark)
    assumed = model.slippage_bps + model.fee_bps

    if cost_grid_bps is None:
        top = max(abs(breakeven) * 1.5, assumed * 2.0, 10.0)
        cost_grid_bps = np.round(np.linspace(0.0, top, 13), 4)
    ccurve = cost_curve(fills, cost_grid_bps, mark)

    dcurve = part = rt = None
    if bar_df is not None:
        dcurve = delay_curve(fills, bar_df, delays, model, mark_price=mark)
        if "volume" in bar_df.columns:
            part = participation(fills, bar_df["volume"].to_numpy(dtype=float))
        rt = random_timing_test(fills, bar_df, model, mark, random_runs, seed)

    report = Report(
        n_fills=len(fills),
        n_bars=None if bar_df is None else len(bar_df),
        turnover=fills.turnover,
        mark_price=mark,
        model=model,
        gross_pnl=gross,
        costs=costs,
        breakeven_bps=breakeven,
        assumed_bps=assumed,
        cost_curve=ccurve,
        delay_curve=dcurve,
        participation=part,
        random_timing=rt,
    )
    report.flags = _flags(report, bar_df is not None)
    return report


def _flags(r: Report, has_bars: bool) -> list[Flag]:
    flags: list[Flag] = []
    net = r.costs.net_pnl
    fee_slip = r.model.fee_bps + r.model.slippage_bps

    if r.gross_pnl <= 0:
        flags.append(Flag(FAIL, "The fills already lose money before any cost is added."))
    elif net <= 0:
        flags.append(Flag(FAIL, f"The edge does not cover the assumed costs: net P&L is {net:,.2f} "
                                f"(break-even cost is {r.breakeven_bps:.2f} bps per fill)."))
    elif fee_slip > 0 and r.breakeven_bps < 2 * fee_slip:
        flags.append(Flag(WARN, f"Thin cost margin: break-even is {r.breakeven_bps:.2f} bps per fill, "
                                f"less than 2x the assumed {fee_slip:.2f} bps."))
    elif fee_slip == 0 and r.model.impact_coef == 0:
        flags.append(Flag(NOTE, "No costs were assumed (fee, slippage and impact are all 0); "
                                f"the strategy tolerates up to {r.breakeven_bps:.2f} bps per fill."))

    if r.n_fills < 30:
        flags.append(Flag(NOTE, f"Only {r.n_fills} fills: every statistic here has very low power."))

    if not has_bars:
        flags.append(Flag(NOTE, "No bars supplied: delay, market impact, capacity and the random-timing "
                                "test were not assessed."))
        return flags

    dc = r.delay_curve
    base = dc[dc["delay_bars"] == 0]
    d1 = dc[dc["delay_bars"] == 1]
    if len(base) and len(d1):
        b, d = base.iloc[0], d1.iloc[0]
        if b["net_pnl"] > 0 and d["gross_pnl"] <= 0:
            flags.append(Flag(FAIL, "The edge disappears with a one-bar execution delay (gross P&L "
                                    "<= 0): the strategy probably trades on information it could not "
                                    "have had in time (look-ahead) or on same-bar fills."))
        elif b["net_pnl"] > 0 and d["net_pnl"] <= 0:
            flags.append(Flag(WARN, "The strategy is profitable only with zero delay: with a one-bar "
                                    "delay, net P&L is non-positive."))
    if dc["fills_clipped"].max() > 0:
        flags.append(Flag(NOTE, "With long delays some fills fall past the last bar and are executed "
                                "on the last bar."))

    if r.participation is None:
        flags.append(Flag(NOTE, "No volume column: market impact and capacity were not assessed."))
    else:
        p = r.participation
        if np.isinf(p).any():
            flags.append(Flag(WARN, f"{int(np.isinf(p).sum())} fill(s) happen in bars with zero volume."))
        finite = p[np.isfinite(p)]
        if len(finite):
            if finite.max() > 0.10:
                flags.append(Flag(WARN, f"Capacity: the largest fill is {finite.max():.1%} of its bar's "
                                        "volume; a fill that large would move the price and may not "
                                        "execute in full."))
            share = float(np.mean(finite > 0.01))
            if share > 0.10:
                flags.append(Flag(NOTE, f"{share:.0%} of fills exceed 1% of bar volume."))
        if r.model.impact_coef == 0:
            flags.append(Flag(NOTE, "Market impact was not modelled (impact_coef = 0); "
                                    "see the participation statistics."))

    rt = r.random_timing
    if rt is not None:
        if rt.p_value > 0.10:
            flags.append(Flag(WARN, f"Not distinguishable from random timing of the same trades "
                                    f"(p = {rt.p_value:.2f}): the P&L may be market drift or luck."))
    return flags


# ----------------------------------------------------------------------------- rendering
def _money(x: float) -> str:
    return f"{x:,.2f}"


def _table(df: pd.DataFrame, formats: dict[str, str]) -> str:
    cols = list(df.columns)
    # Iterate by column, not iterrows(): iterrows() upcasts ints to float in mixed-dtype rows.
    columns = [df[c].tolist() for c in cols]
    align = [":---" if columns[i] and isinstance(columns[i][0], str) else "---:" for i in range(len(cols))]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(align) + "|"]
    for values in zip(*columns):
        cells = [format(v, formats[c]) if c in formats else str(v) for c, v in zip(cols, values)]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_markdown(r: Report) -> str:
    m = r.model
    out = [
        "# Backtest reality check",
        "",
        f"**Verdict: {r.verdict}**  _(only these checks; not proof of live profitability)_",
        "",
        f"- Fills: {r.n_fills}" + (f", bars: {r.n_bars}" if r.n_bars else "") + f", turnover: {_money(r.turnover)}",
        f"- Costs assumed: fee {m.fee_bps:g} bps, slippage {m.slippage_bps:g} bps, "
        f"impact coef {m.impact_coef:g}",
        f"- Final open position marked at {r.mark_price:,.4f}",
        "",
        "## Findings",
        "",
    ]
    out += [f"- **{f.level}** {f.text}" for f in r.flags] or ["- Nothing to report."]

    out += ["", "## P&L waterfall", "", _table(r.waterfall, {"pnl": ",.2f"})]

    out += [
        "",
        "## Cost tolerance",
        "",
        f"Break-even one-way cost: **{r.breakeven_bps:.2f} bps** of every fill's notional "
        f"(assumed fee + slippage: {r.assumed_bps:.2f} bps).",
        "",
        _table(r.cost_curve, {"one_way_cost_bps": ".2f", "net_pnl": ",.2f"}),
    ]

    if r.delay_curve is not None:
        out += [
            "",
            "## Execution delay",
            "",
            "Each fill is moved `delay_bars` later and re-priced with the market move of the close "
            "series; all assumed costs are included.",
            "",
            _table(r.delay_curve, {"delay_bars": "d", "gross_pnl": ",.2f", "net_pnl": ",.2f",
                                   "fills_clipped": "d"}),
        ]

    if r.participation is not None:
        p = r.participation
        finite = p[np.isfinite(p)]
        if len(finite):
            q = np.quantile(finite, [0.5, 0.95, 1.0])
            out += ["", "## Participation (fill size / bar volume)", "",
                    f"median {q[0]:.3%}, 95th percentile {q[1]:.3%}, max {q[2]:.3%}"]

    if r.random_timing is not None:
        rt = r.random_timing
        out += [
            "",
            "## Random-timing baseline",
            "",
            f"Original net P&L {rt.original_pnl:,.2f}; beats {rt.percentile:.1f}% of {rt.n_runs} "
            f"circularly shifted copies of the same trades (median shifted P&L "
            f"{np.median(rt.simulated_pnl):,.2f}); one-sided p = {rt.p_value:.3f}.",
        ]

    out += [
        "",
        "## What this does not tell you",
        "",
        "Fill prices are taken from your backtest, then stressed with simple models. This is not a "
        "replay of an order book: queue position, partial fills, price reaction to your own orders "
        "beyond the square-root model, funding, borrow costs and exchange outages are not modelled. "
        "Passing these checks does not make a strategy profitable.",
        "",
    ]
    return "\n".join(out)


def render_plot(r: Report, path: str) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Plotting needs matplotlib: pip install backtest-realitycheck[plot]") from exc

    panels = 2 + (r.delay_curve is not None) + (r.random_timing is not None)
    fig, axes = plt.subplots(1, panels, figsize=(4.6 * panels, 3.8))
    axes = np.atleast_1d(axes)
    k = 0

    wf = r.waterfall
    steps = wf.iloc[:-1]
    cum = np.cumsum(steps["pnl"].to_numpy())
    left = np.concatenate([[0.0], cum[:-1]])
    colors = ["#4c78a8" if v >= 0 else "#d1495b" for v in steps["pnl"]]
    ax = axes[k]; k += 1
    ax.bar(range(len(steps)), steps["pnl"], bottom=left, color=colors)
    ax.bar(len(steps), r.costs.net_pnl, color="#2e7d32" if r.costs.net_pnl >= 0 else "#b71c1c")
    ax.set_xticks(range(len(wf)), ["gross", "fees", "slippage", "impact", "net"])
    ax.axhline(0, color="k", lw=0.8)
    ax.set_title("P&L waterfall")

    ax = axes[k]; k += 1
    ax.plot(r.cost_curve["one_way_cost_bps"], r.cost_curve["net_pnl"], marker="o", ms=3)
    ax.axhline(0, color="k", lw=0.8)
    ax.axvline(r.assumed_bps, color="#d1495b", ls="--", lw=1, label="assumed")
    if r.breakeven_bps > 0:
        ax.axvline(r.breakeven_bps, color="#2e7d32", ls=":", lw=1, label="break-even")
    ax.set_xlabel("one-way cost, bps"); ax.set_title("Net P&L vs cost"); ax.legend(fontsize=8)

    if r.delay_curve is not None:
        ax = axes[k]; k += 1
        ax.plot(r.delay_curve["delay_bars"], r.delay_curve["net_pnl"], marker="o", label="net")
        ax.plot(r.delay_curve["delay_bars"], r.delay_curve["gross_pnl"], marker="s", ls="--",
                label="gross")
        ax.axhline(0, color="k", lw=0.8)
        ax.set_xlabel("delay, bars"); ax.set_title("P&L vs delay"); ax.legend(fontsize=8)

    if r.random_timing is not None:
        ax = axes[k]; k += 1
        rt = r.random_timing
        ax.hist(rt.simulated_pnl, bins=30, color="#9aa5b1")
        ax.axvline(rt.original_pnl, color="#d1495b", lw=2, label=f"original (p={rt.p_value:.3f})")
        ax.set_title("Random timing"); ax.set_xlabel("net P&L"); ax.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
