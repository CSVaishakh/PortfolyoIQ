# Phase 1 — Temporal leakage audit

Scope: every feature, the label, the split, and the scaler of dataset v2 (`research/pfiq/generator.py`, mode `factor`).
Notation: `t0` = last rebalance session, `d` = decision session, `H` = 21, outcome window = (d, d+H].

## 1. Feature-by-feature audit

| # | Feature | Computed from | Information horizon | Verdict | Test |
|---|---|---|---|---|---|
| 1 | `num_stocks` | holdings chosen at t0 | ≤ t0 | ✅ | — |
| 2 | `max_stock_weight` | current weights w(d) = t·g / tᵀg, where g is the gross return over [t0, d] | ≤ d | ✅ | perturbation test |
| 3 | `top3_concentration` | w(d) | ≤ d | ✅ | perturbation test |
| 4 | `total_weight_drift` | Σ\|wᵢ(d) − 1/N\| | ≤ d | ✅ (definition caveat, §4) | parity + perturbation |
| 5 | `portfolio_return` | Σ wᵢ(d)·(Pᵢ(d)/Pᵢ(t0) − 1) | ≤ d | ✅ | parity + perturbation |
| 6 | `portfolio_volatility` | Σ wᵢ(d)·(Rᵢ − R_p)², the dispersion since t0 | ≤ d | ✅ (naming caveat, §4) | parity + perturbation |
| 7 | `sector_concentration` | max sector weight under w(d) | ≤ d | ✅ | parity |
| 8 | `days_since_last_rebalance` | round(τ·7/5), τ = d − t0 | elapsed time only | ✅ no label term | `test_days_feature_has_no_label_term` |
| 9 | `market_return_30d` | C[d]/C[d−30] − 1 | sessions d−30..d | ✅ | TS parity at 1e-12 over 300 random sessions |
| 10 | `market_volatility_30d` | population std of the 30 daily returns ending at d | d−30..d | ✅ | TS parity; future-close perturbation |
| 11 | `market_drawdown_90d` | (C[d] − max C[d−89..d]) / max | d−89..d | ✅ | TS parity; future-close perturbation |
| 12 | `market_trend` | 1{MA20(d) > MA50(d)} | d−49..d | ✅ | TS parity; future-close perturbation |

**Simulated shocks.** Factor-mode span shocks for [t0, d] are drawn with a scale from the realised index volatility over [t0, d], which is known at d. Forward shocks for (d, d+H] use `market_volatility_30d` at d. They enter **only the label**, never a feature.

**Reversion term.** κ uses market features at d and holding returns over [t0, d]. It is part of the data-generating process for forward returns and enters **only the label**.

## 2. Label

ΔCE = (t − w)ᵀf + A·[Var(w) − Var(t)] − c·‖t − w‖₁ uses the forward returns f over (d, d+H]. That is future information by design. It is the target, and it must never cross a partition boundary.

## 3. Split, purge, embargo, scaler

| Control | Implementation | Evidence |
|---|---|---|
| Partition by decision date | Train 2011-08-01..2019-12-31, validation 2020-01-01..2022-12-30, test 2023-01-02..2026-07-31 | `split_report.json` |
| Purge | Drop a row if its label end ≥ the first session of the next partition. Test rows whose window ends past the data are also dropped (none in practice). | 209 train rows and 202 validation rows purged |
| Embargo | Drop rows decided in the first 10 sessions of validation and of test | 88 validation and 82 test rows embargoed |
| Hard assertion | `assert_no_leakage`: max(train label end) < min(validation decision), and likewise for validation and test. No shared rows. | Asserted in every run and in tests. `test_split_without_purge_would_leak` shows the assertion fails without purging. |
| Scaler | Population mean and std over **train rows only**. Validation and test are never refit. | `apps/model-service/tests/test_contract_v2.py` checks the spec against the train-partition moments at 1e-12 |

### Automated tests

`research/tests/test_temporal.py`:
- `test_every_row_is_dated_on_a_real_session` — every t0, decision and label-end date is a real NIFTY session, and d − t0 = τ, end − d = 21.
- `test_market_features_ignore_future_closes` — perturbing every close after session k leaves all features up to k bit-identical.
- `test_features_use_only_information_up_to_decision_date` — the generator is re-run on a market whose closes are perturbed from session k on.
  - Every row decided before k keeps all 12 features.
  - Every row whose window ends before k keeps its label.
  - Rows whose window straddles k do change their labels, which shows the test has power.
- `test_split_purges_overlapping_outcome_windows`, `test_split_without_purge_would_leak`, `test_overlapping_periods_are_rejected`.
- `test_generator_is_deterministic`.

`research/tests/test_features_parity.py`: the research generator's features equal the production TypeScript functions (`computeMarketFeatures`, `computePortfolioFeatures`) at 1e-12.

## 4. Residual issues (not leakage, but disclosed)

1. **`total_weight_drift` measures drift from equal weight**, not from the investor's targets, even though the label is target-relative. This is a feature-definition limitation inherited from contract v1 and kept for continuity (`featureVersion` 1).
2. **`portfolio_volatility` is a cross-sectional dispersion**, not a time-series volatility.
3. **Market regime is a shared factor.** Every portfolio decided on the same date shares four identical market features and the same realised index move. Rows are therefore not independent, so confidence intervals resample decision dates, not rows (`block_bootstrap_auc`).
4. **The label's prevalence shifts by regime**: positive rate 0.569 (train), 0.620 (validation), 0.540 (test). This is a property of the label under real market history, not leakage. It inflates validation ECE (0.054) compared with test ECE (0.013).
