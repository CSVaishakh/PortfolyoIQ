# Model evaluation guide

Each metric answers a specific question. Reporting the wrong one is how the
original evaluation overstated what was known.

| Question | Metric | Where | Do not use |
|---|---|---|---|
| Does the detector rank decisions by benefit? | ROC-AUC, PR-AUC on a **chronological, purged, embargoed** test set; CI by **date-block** bootstrap | Phase 1 / 3 `results.json → primary.test` | Random or row-order splits (inflate by about 0.01–0.02); i.i.d. row bootstrap (rows sharing a date are not independent) |
| Are its probabilities usable as probabilities? | Brier score, ECE (10 bins) | same | Accuracy at 0.5 |
| Is it stable across market regimes? | Walk-forward yearly AUC; test AUC by year | Phase 1 `walk_forward`, `test_auc_by_year` | One aggregate number |
| Is it learning the decision or a rule? | Rule-label AUC and degeneracy gap on identical rows | Phase 1 `rule_oracle` | — |
| Does federation cost accuracy? | FedAvg against centralized against local-only AUC, mean ± s.d. over ≥ 3 seeds, by partition | Phase 2 `summary.json` | Single-seed runs |
| Is it a good trading rule? | Backtest Sharpe, CAGR, MDD, turnover, costs; paired differences with a **time-block** bootstrap | Phase 4 `results.json` | Classification metrics; per-portfolio-day statistics treated as independent |
| What threshold should be used? | Selected on the **validation backtest** by the label's own CE objective, then frozen | Phase 4 `threshold_selection` | 0.5 by default; any threshold chosen on test data |

## Current numbers (test 2023–2026)

| | Value |
|---|---|
| LR test AUC, dataset v2 (factor) | 0.6338 [0.6208, 0.6479] |
| LR test AUC, dataset v3 (real returns) | 0.6238 [0.6061, 0.6395] |
| ECE (v2 / v3) | 0.0131 / 0.0348 |
| Walk-forward AUC 2015–2025 | 0.6338 ± 0.0246 |
| Real-return AUC at A = 0 (return timing only) | 0.527 |
| Backtest Sharpe: D (θ 0.65) / B calendar / C′ target band / A buy-and-hold | 0.599 / 0.599 / 0.602 / 0.581 |

## Serving implication

The served model's probability is a ranking signal calibrated **for the factor
simulation**. On real-return data its ECE is 0.117, so it should not be shown to
users as a calibrated probability of benefit without recalibration. As a trading
rule, it is only sensible at a high, validated threshold (about 0.65 for the
constituent model). At 0.5, a daily-evaluated detector rebalances hundreds of times.
