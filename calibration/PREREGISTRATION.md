# Calibration pre-registration v1.0.0 (written 2026-12-25, before any result was computed)

Changing anything here needs a new version and a CHANGELOG entry. Old results stay labelled with their version.

## Common
- Data: shared-data series only (report-requirements §39). Entry = close of the first session after the signal is knowable.
- CI: 95% bootstrap, resampling calendar months (cross-ticker and overlapping events are not independent).
- Rule gate: n >= 15 events AND >= 10 distinct months AND the CI of the excess over baseline excludes 0. Otherwise "no rule".
- Universe (ETFs only, no hindsight stock picks): SPY QQQ XLK XLF XLE XLV XLI XLY XLP XLU XLB SMH GLD, from 2006-01-01.
- Posture proxy: DEFENSIVE when SPY closes below its 200-day SMA, else BULLISH. A stand-in for the declared §36 posture, which has no history.

## A. Flash reversal (§35)
- Retrace_k = (C0 - Ck) / (C0 - C-1), k = 1, 3 sessions. Hit (REVERSE) = retrace_1 >= 0.50 or retrace_3 >= 0.75.
- A1 baseline: every daily move with |return| >= 2.5 x trailing 20-day stdev and >= 1.5%.
- A2 cause cells: non-follow-up entries of the pooled flash-moves log, class FLOW / FUNDAMENTAL (log: ECONOMIC) / MIXED / UNDECIDED, one per instrument per 3 sessions.
- Falsifier: the cause split is not useful unless FLOW hit rate minus FUNDAMENTAL hit rate has a CI above 0, with n >= 15 each.

## B. Anticipation vs confirmation (§35), 50-session-high breakout
- CONF: first close above the prior 50-session high (first in 20 sessions). Entry at that close.
- ANT: first close within 2% below the prior 50-session high while above the 50-day SMA (first in 20 sessions). Failed breakouts stay in the sample.
- Outcome: 10- and 21-session return and worst close over the window.
- Falsifier: ANT is not better unless mean(ANT) - mean(CONF) has a CI above 0 AND ANT's 10th percentile is no worse than CONF's.
- ANT (ticker) unlocks: needs n >= 15 dated unlocks. Not tested below that.

## C. Duration triggers (§37), TLT and EDV total return at 21/63/126 sessions, one trigger per 63 sessions
- HY50 / HY100: FRED BAMLH0A0HYM2 minus its 126-observation low first reaches 0.50 / 1.00. Knowable next day.
- C220 / C240: 4-week average of ICSA crosses above 220k / 240k. Knowable observation date + 5 days. Current vintage (revised data).
- Y30: DGS30 set a 252-observation high within the last 20 observations and first stands 0.20 below it.
- ISM, BK1: not tested (no history available to this harness).
- Falsifier: a trigger is not useful unless 63-session mean return minus the unconditional 63-session mean has a CI above 0.

## D. J Bravo swing signals by posture (§36)
- Open-source "JBravo Swing" rules: Buy when min(open, close) > SMA9 while flat; Sell when close < min(SMA9, EMA20) while long. Strong = SMA9, EMA20, SMA180 all above their values 2 bars ago and stacked 9 > 20 > 180.
- Adjusted OHLC. Outcome: 10-session return after a Buy, against every session in the same posture and symbol set.
- Falsifier: no edge in a posture unless the excess mean has a CI above 0.

# Addendum v1.1.0 (2026-12-25, written before any v1.1 number was computed)

Disclosure: v1.0 results, including each ledger event's retrace, had been seen when this was written. The relabel in A4 is therefore not blind.

## A3. Credit-calm proxy for FLOW (framework signal S7), long history
- The A1 large DOWN days. CALM (flow-like) = HYG return that day > -0.5%. STRESSED = HYG return <= -1.0%.
- Falsifier: flow-like moves do not reverse more unless CALM minus STRESSED hit rate has a CI above 0.

## A4. Forced primary cause (overrides the log label, kept in Claude's own events file)
- FUNDAMENTAL: the trigger text names a material, dated data release, company decision or disclosure (or one within the last 2 sessions), or policy action, that points the same way as the move and concerns that instrument or its market.
- FLOW: otherwise (no fresh news, background overhang only, news about something else, or news pointing the other way).
- MIXED only with a written reason why neither rule decides.
- Also reported: FLOW down moves against the large-down-day rate of the SAME instruments, since the ETF baseline has no crypto.

## E. Tail measures (B and D)
- CVaR10 = mean of the worst tenth of window returns; drawdown = worst close in the window against entry; DD5 = share with drawdown <= -5%.
- Falsifier: an entry or signal is not safer unless its CVaR10 minus the comparison's has a CI above 0.

## F. Duration redesign
- Deterioration score, one point each: 4-week claims >= 10% above its 26-week low; BAA10Y >= 0.30 above its 126-observation low (credit stand-in); 3-month unemployment >= 0.3 above its 12-month low (knowable 35 days after month start); card delinquency above a year earlier (knowable 140 days after quarter start). DET = score >= 2.
- DET_ALONE: first day DET turns on. Y30_DET: a Y30 rollover while DET is on. Y30_NODET: a Y30 rollover while DET is off. One per 63 sessions each.
- Falsifier: confirmation adds nothing unless mean(Y30_DET) - mean(DET_ALONE) at 63 sessions has a CI above 0 with n >= 15 each.

## G. ISM
- ISM manufacturing or services employment index crossing below 48 (DBnomics copy, 2021 onward, knowable 35 days after month start). Same outcome and gate as C.

# Addendum v1.2.0 (2026-12-25, written before any v1.2 number was computed)

Disclosure: all v1.0 and v1.1 results had been seen. Canonical §35-41 text (report-requirements-35-41.md) was first read today, after v1.1.0.

## A5. Blind cause labels (supersede A4)
- A separate reviewer labels each ledger event from date, symbol, same-day move and the recorded catalyst text only, using the A4 definitions. Those labels replace A4's. No label is changed after outcomes are joined.
- Limits: the catalyst text was written by the original logger, whose framing can steer a label.
- Falsifier: unchanged from A2.

## C2. §37 triggers as written (C's Y30 rollover and G's employment-below-48 remain as variants, not canonical)
- Y30_PEAK: DGS30 closes at or above its prior 252-observation high while DET (section F) is on. Knowable next day.
- ISM47: either ISM employment index crosses below 47; or a headline index crosses below 48 while BAA10Y is >= 0.30 above its 126-observation low. Testable only with headline history.
- Same outcomes, spacing, gate and falsifier as C.

## H. Untested queue. Every entry: n >= 15 and >= 10 months before any rule; CI of the excess must exclude 0.
- H1 BK1: event = first BK1 score < 35, or a fall of >= 5 within 7 days. Outcome: TLT 63-session return against unconditional. Falsified if the excess CI is not above 0.
- H2 ANT unlocks: event = each dated unlock of >= 1% of float; entry at the close 5 sessions before. Outcome: ANT return to 5 sessions after, minus QQQ. Claim: negative. Falsified if the CI of the excess is not below 0.
- H3 ETF flows: event = a final daily net flow of BTC or ETH spot ETFs beyond 1.5 standard deviations of the trailing 60 sessions. Outcome: next 3-session return of the coin, signed by flow direction. Claim: continuation. Falsified if the CI is not above 0. Secondary not-final prints are excluded.
- H4 Gamma: event = a large move (A1 definition) in SPY or QQQ with a flip published by 2+ sources that day. Claim: the A1 reversal hit rate is lower below the flip than above it. Falsified if above-minus-below does not have a CI above 0.
