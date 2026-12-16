# Pre-registration: PAXG funding carry on Kraken (paper test)

**Status: LOCKED 2026-12-16. The operator approved it ("lock paxg", in the session of that day); the assistant edited this line on that instruction.** No number in this file changes from here. Test day 1 is 2026-12-17 (UTC).
**No paper day counts before the lock.** The logger rows of 2026-12-16 (the manual test row and the 22:05 UTC row) are before the lock and do not count. No orders go to Kraken. No real money. No outcome of the test had been computed at the lock.

## 1. Question

Does a long PAXG spot plus short `PF_PAXGUSD` perpetual earn more than cash, after Kraken's real costs and the real basis?

The test can reject the setup. It cannot prove a lasting edge: 90 days give 3 monthly points.

## 2. Why we open this

Phase 1 of this repo passed on 2026-12-16 for BTC and ETH, but the carry (about 3.3% net) is not better than cash (4.1%). A scan of 176 Kraken perps then found PAXG:

| Measure (data to 2026-12-16) | Value |
|---|---:|
| Gross carry, 12 months | 9.37% |
| 180 days / 90 days / 30 days | 10.75% / 14.45% / 10.36% |
| 3x cost screen | 31.2x |
| Negative months | 1 of 13 |
| Perp volume in 24 h | $0.44M |
| Perp open interest | about $1.26M |
| Spot volume in 24 h (PAXG/USD) | $1.10M |

This data is now seen. **It does not count toward the pass rules.**

Known weak points:

- PAXG was picked from 176 perps after five filters. The best of many looks better than it is. Treat the 9.37% as an upper bound.
- The book is thin. A $10,000 stake is already 2% of the daily perp volume.
- 13 months of funding history exist. The 2025-2026 regime may not last.
- Basis risk (spot against perp) is not measured yet. This test measures it.
- The EEA margin rules for `PF_PAXGUSD` are not checked (section 9, gate G1).

## 3. Frozen setup

| Item | Value |
|---|---|
| Long leg | PAXG spot, `PAXG/USD` on Kraken |
| Short leg | `PF_PAXGUSD` perpetual, same notional |
| Paper stake | $10,000 notional |
| Capital for ROI | 1.10 x notional ($11,000). It covers the 3% PAXG haircut and the initial margin. |
| Entry | One entry, at the first logger row of test day 1: the row of 2026-12-17T00:05Z. Fill: spot at the mid plus the logged `spot_buy_bp` (average fill of $10,000 on the ask side), perp at the mark side of the book minus the logged `perp_sell_bp` (bid side). No re-entry rule. |
| Rebalance | Only when the legs differ by more than 5% of notional. |
| Funding | Kraken's hourly rates from the public API (`historicalfundingrates`, `relativeFundingRate`). |
| Data log | Each hour: funding, spot mid, perp mark, best bid and ask of both books, and the price to fill $10,000 on each book. |
| Cash benchmark | 13-week T-bill, **4.275%** (`^IRX` close of 2026-12-16, the lock day). It is fixed for the whole test. |

## 4. Cost of the paper position

- Fee: Kraken Pro tier 1 on 2026-12-16 (checked): spot 0.40% maker / 0.80% taker, futures 0.020% maker / 0.050% taker. Count spot at the maker rate (limit orders): 40 bp per side. Count the perp at the taker rate: 5 bp per side. The check of 2026-12-16 is the lock-day check (the lock is made the same day): the numbers above stand.
- Fill: the average price to fill the full order on the real book at that moment. If the book is too thin for $10,000, count 100 bp and log it.
- Collateral conversion: 0.5% one time (EEA list for PAXG). Count it at entry.
- Funding: Kraken's real rates, paid or received each hour.
- Basis: mark both legs to market each hour. Basis PnL counts in the result.

## 5. Duration

The verdict is due 90 days after test day 1: on **2027-03-17**.
If the perp volume rule (section 7) is broken, the test ends early.
If 12 months pass before 90 clean days, the verdict is INCONCLUSIVE. INCONCLUSIVE counts as no.

## 6. Pass rules (all five)

| # | Rule | Limit |
|---|---|---|
| P1 | Net ROI on capital, by the formula under this table | at least cash benchmark + 2.0 points |
| P2 | Basis: largest absolute gap between spot mid and perp mark | 1.0% or less |
| P3 | Cost: mean round-trip book cost for $10,000, in bp (entry and exit, both legs) | 30 bp or less |
| P4 | Largest drawdown of cumulative net carry (funding + basis PnL) | 1.5% of notional or less |
| P5 | Uptime: share of hours with a full data record | 95% or more |

**P1 formula.** The costs are paid once, so they are spread over a holding year, not over the 90 days of the test.

    carry     = (sum of funding + basis PnL over the test) x 365 / test days
    one_time  = entry costs + exit costs (fees, book cost, 0.5% conversion at entry), counted in full
    net ROI   = (carry - one_time) / capital

Both costs and carry are in dollars on the $10,000 stake. Capital is $11,000.
Example with the 12-month figures: carry 9.37% of $10,000 = $937. One-time costs, with the tier 1 fees of section 4: spot maker 2 x 40 bp + perp taker 2 x 5 bp + book cost about 10 bp + conversion 50 bp = about 150 bp, or $150. Net ROI = ($937 - $150) / $11,000 = 7.2%. That passes against 4.275% + 2.0 = 6.275%.
Break-even: gross carry of about 8.4% of notional ($690 + $150 = $840 on $10,000). Below that, P1 fails. If spot fills at the taker rate (80 bp per side), one-time costs are about $230 and the break-even is about 9.2%, below the 9.37% of the last 12 months by only 0.2 points.
Earlier versions of this draft used about $91 of costs and a break-even of 7.6%, then a T-bill of 4.12% and a break-even of 8.2%. The first used a spot fee that was too low. The second used an older T-bill value.
The assumption is one full year of holding. A shorter holding in real use earns less after the same costs. State this in the verdict.

Report, but do not judge: net ROI without the best week, funding per month, longest run of days with negative funding.

## 7. Stop early

- P4 breached: FAIL.
- Perp volume in 24 h below $0.2M on 14 days in a row: FAIL (the book cannot take the stake).
- Annualized funding below the cash benchmark in two 30-day windows in a row: FAIL.
- The logger is down for more than 72 hours: restart the test from zero.

## 8. After the verdict

- **FAIL or INCONCLUSIVE:** this carry line stays closed. No second run with changed numbers.
- **PASS:** we may discuss a real stake, starting small (at most $1,000), under a new locked document. PASS does not approve any money.

## 9. Gates

- **G1. Venue (before real money, not before the paper test).** Confirm in the Kraken account that an EEA client (Romania) can open `PF_PAXGUSD`, and read the margin schedule for it. If not: the line stops there and no real stake is possible. Status 2026-12-16: PARTIAL. The Kraken account shows "Verified" (the tier is not shown) and the country is Romania (EEA). Kraken's EEA rules need a full verification, a questionnaire, a TIN and the derivatives terms: these steps are not done. Whether the EEA entity offers the `PF_PAXGUSD` contract is not confirmed. The paper test uses public data and does not need it. A PASS cannot lead to real money until this gate is closed.
- **G2. Collateral (before real money, not before the paper test).** Confirm PAXG counts as collateral (3% haircut) in the EEA Multi-M wallet. Status: NOT CHECKED. The 2026-12-16 support page lists it.
- **G3. Logger.** DONE 2026-12-16. `fin-paxg-log.timer` runs hourly at :05 on the VM, public data only, no API key. The first scheduled row (2026-12-16T22:05Z) wrote without error.

## 10. Not allowed during the test

No change to the asset, the stake, the capital rule, the benchmark or these limits.
