# fin-crypto-carry

Delta-neutral crypto carry: long spot + short perpetual futures on the same asset to collect positive funding (~88% of days).

**Status:** Unvalidated spike — highest backtest Sharpe, lowest future conviction due to rapid edge decay. Gated on Kraken futures access and Phase 1 validation.

## Quick start (validation plan)

1. **Check venue access (Phase 0):** Confirm Kraken futures access is active. If not, stop.
2. **Pull real Kraken data (Phase 1):** Fetch Kraken historical funding rates, compare to Binance, and model Kraken taker/maker fees, funding frequency, and margin interest.
3. **Screen at 2025–2026 rates only (Phase 1):** Copy `scripts/quant_honesty.py` from `fin-trading-engine`. Test at 2025–2026 rates (1.8–2% ann.), not the 6-year average. **Kill** if it fails the 3× cost screen or extrapolates to <1% ann. by 2027.
4. **Build execution (Phase 2, only if Phase 1 passes):** Simultaneous Kraken spot buy + perp short to avoid entry basis risk; monitor funding, delta, and margin; add exits for persistent negative funding, basis collapse, or margin risk.
5. **Test live (Phase 3):** Pre-register go/no-go criteria, then run Kraken paper (if available) or a $1k live test.

## Backtest results (Binance proxy)

Origin: spike in `fin-trading-engine` (`results/spike_three_strategies_2026-08-21.md`). 6.4-year backtest using Binance funding CSVs as a proxy for Kraken. Highest Sharpe across 85 perp trials and 3 strategy-class spikes.

| Symbol | Sharpe | Ann ret | Max DD | Monthly WR | t-stat | Tail | Cost (% gross) |
|---|---|---|---|---|---|---|---|
| **BTC** | **2.40** | **+5.5%** | **0.4%** | **88.3%** | **+5.97** | **OK** | 10.5% |
| **ETH** | **2.25** | **+6.7%** | **0.9%** | **88.3%** | **+5.57** | **OK** | 8.8% |

- Both pass the 3× cost screen with <1% max drawdown (delta-neutral cancels price moves).
- Structural carry: speculators pay to be long (~87–88% positive funding days), backed by academic literature and institutional quant desks.

## Annual edge decay

| Year | BTC | ETH |
|---|---|---|
| 2020 | +8.3% | +13.9% |
| 2021 | +15.6% | +19.6% |
| 2022 | +1.5% | -0.3% |
| 2023 | +3.3% | +3.5% |
| 2024 | +5.5% | +6.0% |
| 2025 | +1.9% | +1.8% |
| 2026 | -0.2% | -0.3% |

- Yield fell from 15–20% (2020–2021) to 2–3% (2024–2025) to near-zero in 2026 as more carry desks entered.
- The 2.40 Sharpe comes mostly from 2020–2021; do not use the 6-year average to size or approve the trade.

## Unmodeled gaps & primary risk

- **Crowding (primary risk):** At 2% annual yield and 10% cost, a $50k position nets ~$900/yr — likely too small for the complexity and counterparty risk.
- **Venue proxy:** Binance funding rates are not Kraken rates; lower Kraken rates could erase the edge.
- **Missing Kraken costs:** Taker/maker fees, funding frequency, margin requirements, and entry spot-to-perp basis are not modeled.
- **Exchange & tail risks:** Counterparty risk, liquidation cascades, and basis collapse in extreme vol are not modeled.
- **Negative streaks:** Worst negative-funding streak was 11–13 days (ETH also went slightly negative in 2022); requires a capital reserve.
