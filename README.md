# backtest-realitycheck

Take the trades from your backtest and find out **how much of the profit survives realistic execution** - before you put money behind it.

It does one thing: stress-tests the *execution assumptions* of a finished backtest. It is not a backtesting engine and not an order-book simulator.

## What it checks

| Check | Question it answers |
|---|---|
| **P&L waterfall** | Gross P&L -> fees -> fixed slippage -> market impact -> net. Where does the edge leak? |
| **Break-even cost** | How many basis points of cost per fill drive the net P&L to exactly zero? Compare it with what you will really pay. |
| **Execution delay** | What if every fill happens 1, 2, 3, 5 bars later? An edge that vanishes after one bar usually means look-ahead or same-bar fills. |
| **Market impact & capacity** | Square-root impact model (`Y * sigma * sqrt(size / bar_volume)`) and each fill's share of bar volume. |
| **Random-timing baseline** | Does the P&L beat the *same trades* (same sides, sizes, spacing) placed at random moments? |

The report ends with findings (`FAIL` / `WARN` / `NOTE`) and a verdict. A passing verdict means "no red flags in these checks", never "this will make money".

## Install and use

```bash
pip install -e ".[dev]"      # numpy, pandas, matplotlib, pytest
pytest                       # 43 tests
python examples/demo.py      # three synthetic strategies, reports in examples/output/
```

Command line:

```bash
realitycheck trades.csv --bars bars.csv --fee-bps 5 --slippage-bps 2 \
    --impact-coef 1 --delays 0,1,2,5 --out report.md --plot report.png
```

The exit code is `1` on a `FAIL` verdict, `2` on bad input, `0` otherwise (usable in CI).

Python:

```python
from realitycheck import CostModel, run_checks, trades_from_positions

trades = trades_from_positions(position_series, close_series)   # or build your own frame
report = run_checks(trades, bars, CostModel(fee_bps=5, slippage_bps=2, impact_coef=1.0))
print(report.verdict)
print(report.to_markdown())
report.plot("report.png")
```

### Input format

`trades.csv` - one row per fill: `timestamp, side, price, size`
(`side` is `buy`/`sell` or `+1`/`-1`; `size > 0` in base-asset units; timestamps must be ISO-8601 strings, not epoch numbers - they are ambiguous and are refused rather than guessed).

`bars.csv` - `timestamp, close` and optionally `open, high, low, volume`. A bar is `[timestamp, next timestamp)`. Without `bars` only the cost checks run; the report says what was skipped. Without `volume`, impact and capacity are skipped.

## Example output (synthetic data)

`python examples/demo.py` with costs of 5 bps fee + 2 bps slippage + impact:

| strategy | fills | gross P&L | net P&L | break-even bps | verdict |
|---|---:|---:|---:|---:|---|
| MA crossover on a pure random walk | 112 | 7.9 | -8.2 | 3.84 | FAIL |
| Look-ahead (peeks at the next bar) | 1969 | 1,554.9 | 1,174.0 | 31.83 | FAIL |
| Mean reversion on a mean-reverting price | 250 | 172.5 | 152.8 | 68.97 | NO RED FLAGS |

What the checks say:

* **MA crossover** - on a random walk there is no edge, and the tool says so: the strategy's gross profit (7.9) is below its costs, and the break-even cost (3.8 bps) is below the assumed 7 bps.
* **Look-ahead** - the net P&L of +1,174 looks excellent, and the random-timing baseline agrees (p = 0.002), so that test alone would **not** catch it. The delay test does: with a one-bar delay gross P&L falls from +1,555 to -5.8. See `examples/output/lookahead_report.md`.
* **Mean reversion** - the data is an Ornstein-Uhlenbeck process, so a real edge exists *by construction*. It passes all checks. This demonstrates that the tool does not fail everything; it says nothing about real markets.

![lookahead](examples/output/lookahead.png)

## How the numbers are computed

Everything is recomputed from the fills with a single formula, so scenarios are comparable:

```
PnL = -sum(signed_size * exec_price) + final_position * mark_price - fees
exec_price = fill_price * (1 + side * (slippage + impact))
```

* The final open position is valued at the last fill price (override with `mark_price`), identically in every scenario.
* PnL is linear in a per-fill adverse price move, so break-even is exactly `gross_pnl / turnover`; the tests verify it drives net P&L to zero.
* Delay moves each fill `d` bars later and scales its price by `close[t+d] / close[t]`. This assumes your fill prices track the close series (i.e. the backtest fills at the close).
* Random timing circularly shifts all fills together by a random number of bars, re-prices them at the close and charges the same costs; `p = (1 + #{shifted >= original}) / (runs + 1)`.
* Volatility for the impact model is the standard deviation of the previous `vol_window` log returns, strictly before the fill bar.

## Limitations - read before trusting a result

* **Not a replay of the market.** Queue position, partial fills, hidden liquidity, exchange outages, funding and borrow costs are not modelled. For crypto CEX/DEX execution (gas, AMM curve, MEV) this tool is only a coarse first filter.
* **The impact coefficient is a default, not a measurement.** `impact_coef = 1` is a common order of magnitude for the square-root law, not a calibrated value for your venue. Treat impact results as a sensitivity analysis and calibrate against your own executions.
* **Slippage is a flat number you supply**, and the same for every fill.
* **Delay is modelled with the close series only**, and a fill delayed past the last bar is executed on the last bar (reported as `fills_clipped`).
* **The random-timing p-value is not a proof of edge.** A long-only strategy in a trending market, or too few fills, gives high p-values; a look-ahead strategy gives a tiny one. Circular shifts also preserve some of the price path's structure.
* **Few fills = little power.** Under 30 fills the report warns.
* **The demo uses simulated data.** It shows that the code behaves as designed, not that any strategy works.
* The tool cannot detect look-ahead in *signals* directly; it only sees its footprint (the edge disappearing under delay).

## Project layout

```
src/realitycheck/
  data.py      validation of trades/bars, bar lookup, positions -> fills
  engine.py    PnL, cost model, delay, break-even, cost curve
  baseline.py  random-timing test
  report.py    flags, verdict, Markdown and plot
  cli.py       command line
tests/         43 tests with hand-computed expected values
examples/      demo.py and its generated output
```

## License

Apache-2.0, see `LICENSE`.
