# Phase 4: Portfolio-level backtest

Reproduce (about 4 min on 4 CPU workers):
```
research/.venv/bin/python research/experiments/phase4_backtesting/run.py > research/experiments/phase4_backtesting/console.txt
research/.venv/bin/python research/scripts/make_figures.py phase4
```
- Config: `research/configs/phase4_backtesting.json`
- Outputs (`research/experiments/phase4_backtesting/`):
  - `results.json`: everything below
  - `tables/test_summary_mean.csv`
  - `tables/sensitivity.csv`
  - `curves.json`: average-portfolio curves and per-portfolio statistics
  - `run_meta.json`
- Figures: `research/figures/p4_*.pdf`
- Engine: `research/pfiq/backtest.py`. Tests: `research/tests/test_backtest.py` (10 tests).

## 1. Question

Does the rebalancing-necessity detector, used as a **trading rule**, produce better
portfolio outcomes than simple rules once real prices, execution delay and costs
are applied? Classification AUC cannot answer this: a detector can rank
decisions well and still trade badly, or the reverse.

## 2. Protocol

| Item | Choice |
|---|---|
| Prices | real adjusted closes of point-in-time NIFTY 50 members (Phase 3 data) |
| Portfolios | basket profiles of paper Table T3, formed **on the first session of the period** from members eligible that day. Validation: 200 portfolios (seed 20261001). Test: a different sample of 300 portfolios (seed 20261002) |
| Periods | validation 2020-01-01 → 2022-12-30 (746 sessions); **test 2023-01-02 → 2026-07-31 (882 sessions)** |
| Execution | signal from information up to the close of session x, **executed at the close of x+1**; fractional shares; fully invested; holdings fixed (no reconstitution); a holding that stops trading is carried at its last price |
| Cost | V′ = V − c·Σ\|tᵢV′ − vᵢ\| (exact, both legs), c = 35 bps; also 10/20/50 bps. The initial purchase is identical for all strategies and is not charged |
| Risk-free rate | 6 % p.a. constant (an approximation of Indian 91-day T-bill yields over 2023–26; no series was used). Also reported at rf = 0 |
| Annualisation | 252 sessions; Sharpe = √252·mean(excess)/sd(r) |
| Drawdown | close-to-close, from the running peak |

**Strategies.**

| | Rule | Origin |
|---|---|---|
| A | buy and hold | paper baseline |
| B | rebalance to target every 90 sessions | paper baseline |
| C | `total_weight_drift` > 0.20 ∧ `max_stock_weight` > 0.35 | paper's band rule, on the contract features |
| C′ | Σ\|wᵢ − tᵢ\| > 0.20 | **added**: a conventional target-relative band (see §4.1) |
| D | rebalance when p(x) ≥ θ | ML detector, LR on the 12 contract features |

There are two D models, both trained **only on decisions dated ≤ 2019**:
- `D_factor`: the shipped contract model (factor corpus v2, Phase 1)
- `D_constituent`: the same pipeline retrained on the constituent corpus v3 train partition (Phase 3). It is the primary model.

**Threshold selection (frozen before test).** For each model, θ is chosen from
{0.30, 0.35, …, 0.95} on the validation backtest. The objective is the label's own
criterion: the mean realised certainty equivalent 21·mean(r) − A·21·var(r), with
A = 45. Ties go to the higher threshold. θ is not chosen on test data, and the
test portfolios are never seen during selection. As a diagnostic, the run also
records the threshold that would maximise mean Sharpe (rf = 0), but it does not use it.

**Inference.** Portfolio-days are not treated as independent. Two procedures are used:
1. **Cross-portfolio paired bootstrap.** 2,000 resamples of per-portfolio
   metric differences (D − X) on identical portfolios and prices. This captures
   variation across portfolio compositions, but all portfolios share one market
   path, so **it understates uncertainty about the market path**.
2. **Circular block bootstrap over time.** Blocks of 21 sessions, 2,000 resamples
   of the daily return difference of the equal-weighted average portfolio. This
   is the relevant interval for the claim "this rule would have done better over
   2023–26".

## 3. Validation results and threshold selection

| Strategy | Sharpe (rf 6 %) | CAGR | MDD | CE utility | Rebalances (mean) |
|---|---|---|---|---|---|
| A buy & hold | 0.591 | 19.3 % | −39.9 % | −0.2495 | 0 |
| B calendar 90 | 0.674 | 21.7 % | −39.9 % | −0.2498 | 8 |
| C drift band | 0.612 | 19.9 % | −39.9 % | −0.2550 | 261 |
| C′ target band | 0.673 | 21.8 % | −39.6 % | −0.2581 | 2.9 |
| D_factor @ 0.95 | 0.637 | 20.5 % | −39.9 % | −0.2455 | 2.1 |
| D_constituent @ 0.65 | 0.618 | 20.1 % | −39.8 % | **−0.2443** | 2.1 |

- D_constituent: θ = **0.65**. The validation Sharpe at rf = 0 would be maximised at
  θ = 0.40, which means rebalancing on every session (745 times).
- D_factor: θ = **0.95**, the upper edge of the grid. The CE objective was
  still increasing, so the factor model's probabilities are too high on real-price
  portfolios (consistent with its ECE of 0.117 in Phase 3). Its effective rule is "almost never".
- The validation period contains the 2020 crash, so CE utility is dominated by the
  variance term. The D models win on the objective they were selected on, but
  B and C′ have the higher validation Sharpe. **The choice of selection objective
  changes the operating point substantially.**

## 4. Test results (2023-01 → 2026-07, 300 portfolios, c = 35 bps)

Means across portfolios. Full table: `tables/test_summary_mean.csv`. Figures:
`p4_equity_drawdown_sharpe`, `p4_turnover_costs`.

| Strategy | Ann. return | CAGR | Vol | Sharpe | Sortino | MDD | Calmar | Rebalances | Turnover | Costs | Final value |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A buy & hold | 14.99 % | 14.74 % | 16.10 % | 0.581 | 0.823 | −22.2 % | 0.713 | 0 | 0 | 0 | 1.6359 |
| B calendar 90 | 15.14 % | 14.94 % | 16.01 % | 0.599 | 0.852 | −21.3 % | 0.764 | 9 | 0.72 | 0.0036 | 1.6468 |
| C drift band | 14.91 % | 14.65 % | 16.11 % | 0.580 | 0.822 | −22.2 % | 0.716 | 329 (median 0) | 2.14 | 0.0106 | 1.6319 |
| C′ target band | 15.26 % | **15.06 %** | 16.06 % | **0.602** | **0.856** | −21.3 % | **0.768** | 1.5 | 0.31 | 0.0016 | **1.6527** |
| D_factor (θ 0.95) | 15.05 % | 14.85 % | 15.96 % | 0.594 | 0.844 | −21.3 % | 0.759 | 1.5 | 0.24 | 0.0013 | 1.6416 |
| **D_constituent (θ 0.65)** | 15.13 % | 14.94 % | **15.93 %** | 0.599 | 0.852 | −21.4 % | 0.759 | 1.8 | 0.15 | **0.0008** | 1.6459 |
| D_constituent @ 0.50 (not selected) | 14.92 % | 14.69 % | 16.00 % | 0.587 | 0.834 | −21.4 % | 0.754 | 362 | 2.51 | 0.0123 | 1.6335 |

At rf = 0 the Sharpe ratios are about 0.38 higher (A 0.958, B 0.979, D_constituent
0.980, C′ 0.982), and the ordering is unchanged (`test_summary_rf0`).

### 4.1 The paper's drift-band rule is mis-specified

`total_weight_drift` is Σ|wᵢ − 1/N|, the drift from **equal** weight. For a
portfolio whose *targets* are unequal, the rule is already true at the target
weights. In that case it fires after every rebalance, i.e. on every session, and
trades away a little of the portfolio each day. For diversified portfolios the
condition `max_stock_weight > 0.35` is never met, so the rule never fires.

The per-profile results show exactly this:
- whole-universe, broad and mid portfolios: 0 rebalances
- single-sector, focused and dominant-position portfolios: 492–828 rebalances in 882 sessions

The rule is reported as specified (C). The added C′ is the conventional
band it was presumably meant to be. This defect also affects the original paper's
classification comparison, where C was scored as a decision rule. Test
`test_paper_band_rule_is_degenerate_for_unequal_targets` documents it.

### 4.2 Paired comparisons for D_constituent

| D_constituent − X | ΔSharpe, cross-portfolio [95 % CI] | ΔCAGR [95 % CI] | Share of portfolios D > X | Δ ann. return of avg. portfolio, **time-block** [95 % CI] |
|---|---|---|---|---|
| A buy & hold | +0.018 [+0.014, +0.022] | +0.20 pp [+0.13, +0.27] | 56 % | +0.16 pp [−0.38, +0.67] |
| B calendar 90 | +0.001 [−0.003, +0.005] | +0.00 pp [−0.07, +0.07] | 48 % | −0.01 pp [−0.46, +0.43] |
| C drift band | +0.020 [+0.016, +0.024] | +0.29 pp [+0.22, +0.37] | 62 % | +0.23 pp [−0.15, +0.61] |
| C′ target band | −0.003 [−0.007, +0.002] | −0.12 pp [−0.21, −0.03] | 45 % | −0.12 pp [−0.39, +0.15] |

The same comparisons for D_factor:
- D_factor − C′: ΔSharpe −0.009 [−0.012, −0.005]; time-block Δ ann. return −0.20 pp [−0.40, −0.01]. This is the **only** comparison that is significant under the time-block bootstrap.
- D_factor − B: ΔSharpe −0.005 [−0.008, −0.002].

**Reading.**
1. Across portfolio compositions, the detector reliably beats **never
   rebalancing** and the **degenerate paper band rule**. The effect is small: about 0.02
   Sharpe and 0.2–0.3 pp CAGR, mostly through lower volatility (−0.17 pp)
   and a shallower drawdown (+0.86 pp).
2. It is **statistically indistinguishable from a 90-session calendar rule** and
   **slightly worse than a plain 20 % target band** (−0.12 pp CAGR in the cross-portfolio
   bootstrap). The time-block interval for C′ spans zero.
3. **No comparison of D_constituent survives the time-block bootstrap.** Over a
   single 3.6-year path, the differences between every rebalancing strategy tested
   (≤ 0.3 pp a year) are well inside market-path noise (CI half-width about 0.3–0.5 pp).
4. The detector reaches B-level performance with **a quarter of B's costs**
   (0.08 % against 0.36 % of initial value) and a fifth of its turnover. This is
   the one robust advantage, and it matters most when costs are high (§5).

### 4.3 Regimes (calendar years of the test period)

Sharpe (rf 6 %) of the average portfolio:

| Year | NIFTY 50 | A | B | C | C′ | D_factor | D_constituent |
|---|---|---|---|---|---|---|---|
| 2023 | +19.4 % | 2.334 | 2.314 | 2.309 | **2.342** | 2.328 | 2.327 |
| 2024 | +8.8 % | 0.454 | 0.469 | 0.450 | **0.471** | 0.456 | 0.469 |
| 2025 | +10.1 % | 0.512 | 0.584 | 0.523 | **0.597** | **0.597** | 0.588 |
| 2026 (to Jul) | −6.7 % | **−0.384** | −0.395 | −0.404 | −0.421 | −0.436 | −0.412 |

No strategy dominates in every year. In the 2026 drawdown, buy-and-hold does best
(winners kept running), and the ML rule is not protective. That is
consistent with Phase 3's finding that the detector is a risk-reduction signal
with little return-timing content.

### 4.4 Portfolio profiles

Mean Sharpe (mean rebalances):

| Profile (n) | A | B | C | C′ | D_constituent |
|---|---|---|---|---|---|
| whole universe (27) | 0.723 (0) | 0.746 (9) | 0.723 (0) | **0.761** (2.0) | 0.743 (0.6) |
| broad (75) | 0.671 (0) | 0.693 (9) | 0.671 (0) | **0.699** (1.8) | 0.693 (0.9) |
| mid (48) | 0.614 (0) | **0.637** (9) | 0.614 (0) | 0.636 (1.7) | **0.637** (1.0) |
| single sector (52) | 0.470 (0) | 0.480 (9) | 0.467 (492) | 0.483 (1.2) | **0.489** (2.8) |
| focused (48) | 0.594 (0) | **0.615** (9) | 0.598 (662) | **0.615** (1.5) | 0.607 (2.1) |
| dominant position (50) | 0.442 (0) | 0.449 (9) | 0.433 (828) | 0.450 (0.9) | **0.452** (2.9) |

The detector trades more for concentrated books (about 2.9 rebalances) than for diversified ones
(about 0.6–1.0), which is the intended behaviour. It is marginally best on the two most
concentrated profiles, but the margins are around 0.003 Sharpe.

## 5. Sensitivity (model retrained and θ re-selected on validation for each scenario)

`tables/sensitivity.csv`; figure `p4_cost_sensitivity`.

| c (bps) | A | θ_D | Sharpe B | C | C′ | D | D − B | D − C′ |
|---|---|---|---|---|---|---|---|---|
| 10 | 45 | 0.65 | 0.602 | 0.588 | 0.604 | 0.599 | −0.003 | −0.005 |
| 20 | 45 | 0.65 | 0.601 | 0.585 | 0.603 | 0.599 | −0.002 | −0.004 |
| 35 | 45 | 0.65 | 0.599 | 0.580 | 0.602 | 0.599 | +0.001 | −0.003 |
| 50 | 45 | 0.65 | 0.597 | 0.575 | 0.601 | 0.599 | +0.002 | −0.002 |
| 35 | 10 | 0.85 | 0.599 | 0.580 | 0.602 | 0.591 | −0.008 | −0.011 |
| 35 | 100 | 0.60 | 0.599 | 0.580 | 0.602 | 0.595 | −0.003 | −0.007 |

Buy-and-hold Sharpe is 0.581 throughout.

- Higher costs hurt B and especially C (C falls 0.013 Sharpe from 10 to 50 bps) and
  barely move D, which trades about 1.7–2 times per portfolio. D overtakes B above
  about 30 bps, but the margins are 0.001–0.002 Sharpe.
- C′ is the best rule in every scenario.
- Low risk aversion (A = 10) moves the selected θ to 0.85. D then barely trades
  (0.2 rebalances) and falls towards buy-and-hold. High risk aversion (A = 100) gives
  θ = 0.60 and 30 rebalances, with no gain.

## 6. Conclusions

1. **Negative result on the headline question.** On real prices with honest
   execution and a threshold frozen on validation, the ML detector does **not**
   produce statistically distinguishable portfolio outcomes from a 90-session
   calendar rule or a simple 20 % target band. It is slightly behind the target band
   on point estimates.
2. It does beat buy-and-hold and the paper's band rule across portfolio
   compositions, by about 0.02 Sharpe. That margin is not significant over time with one market path.
3. Its genuine advantage is **economy**: the same risk-adjusted performance as
   calendar rebalancing at about 25 % of the cost and turnover.
4. **Thresholding is decisive.** The same model at the default p ≥ 0.5 rebalances
   362 times and underperforms everything except C. A classification threshold is
   not a trading rule. In the original product, a p ≥ 0.5 detector evaluated daily
   would behave like this unselected variant.
5. The paper's drift-band rule (C) is mis-specified for portfolios with unequal targets.

## 7. Limitations

- One market path (2023-01 → 2026-07, 882 sessions). The time-block intervals are
  wide, and no strategy difference of this size can be detected with this data.
- Synthetic portfolios. No taxes. Flat proportional cost with no spread, impact or liquidity model.
  No cash flows (contributions or withdrawals), which in practice drive much rebalancing.
- Constant risk-free rate. Point-in-time membership from Wikipedia. Seven delisted
  symbols have no prices. Of these, only HDFC was a member during the backtest periods
  (validation, and test until its merger on 2023-07-13). It could not be held, so
  portfolios formed on those start dates exclude it.
- Holdings are fixed at the start and not reconstituted with index changes. This is deliberate, since an
  investor's book is not an index fund.
- The detector sees only the 12 contract features. The backtest evaluates that
  shipped design, not the best possible ML rebalancer.
