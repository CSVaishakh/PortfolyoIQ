# Phase 1 — Baseline versus corrected evaluation

Reproduce:
```
research/.venv/bin/python research/experiments/phase0_baseline/reproduce_baseline.py   # original protocol
research/.venv/bin/python research/experiments/phase1_temporal/run.py                    # corrected protocol
research/.venv/bin/python research/scripts/make_contract.py                              # contract v2
```
Seeds: generator 20260804; comparators 20260804; random-split repeats seeds 20260805–20260824; block bootstrap 20260804.
Outputs: `research/experiments/phase1_temporal/{results.json, split_report.json, run_meta.json, tables/}`.

## 1. What changed

| Aspect | Original (v1) | Corrected (v2) |
|---|---|---|
| Dataset | `demo-dataset.csv`: 30,000 rows, **undated**, generator source unavailable | `dataset-v2.csv`: 30,000 rows from a rebuilt documented generator. Every row carries t0, decision and label-end dates on real NIFTY sessions, 3,485 distinct decision dates from 2012-04-18 to 2026-07-02. |
| Split | Source-row order 60/20/20 | Chronological by decision date: train ≤ 2019, validation 2020–2022, test 2023–2026 |
| Outcome windows | May straddle partitions | Purged (411 rows), plus a 10-session embargo (170 rows) |
| Scaler | Fitted on the legacy 5,000-row heuristic corpus | Fitted on the 15,986 train rows only (`scalerVersion` 2) |
| Cross-validation | Undated 5-fold KFold | Expanding-window walk-forward by year (2015–2025), purged and embargoed |
| CIs | Row bootstrap | Bootstrap over decision dates (850 test dates) |

The v2 corpus is a **reconstruction**. Its feature distributions match v1 closely (for example mean `num_stocks` 12.83 vs 12.91, `days` 122.1 vs 122.7, `market_volatility_30d` 0.0085 vs 0.0090). Its positive rate does not: 0.572 vs 0.501. I did not tune constants to recover v1's balance. The v1 and v2 results are therefore not the same experiment and are reported side by side, never merged.

## 2. Headline results

| Quantity | v1 baseline (row order, legacy scaler) | v2 corrected (chronological, purged, train scaler) |
|---|---|---|
| LR test ROC-AUC | 0.6489 | **0.6338** (date-block 95% CI [0.6208, 0.6479]) |
| LR validation ROC-AUC | 0.6585 | 0.6543 |
| CV ROC-AUC | 0.6519 ± 0.0094 (5-fold, undated) | **0.6338 ± 0.0246** (walk-forward, 11 yearly folds) |
| Test accuracy / F1 / MCC | 0.6022 / 0.5684 / 0.2079 | 0.5984 / 0.6426 / 0.1866 |
| Test Brier / ECE | 0.2336 / 0.0214 | 0.2348 / 0.0131 |
| Majority-class accuracy (test) | 0.5027 | 0.5401 |
| Random forest test AUC | 0.6790 | 0.6463 |
| Gradient boosting test AUC | 0.6743 | 0.6447 |
| SVM-RBF test AUC | 0.6702 | 0.6463 |
| Rule-label classifier test AUC | 0.9890 | 0.9845 |
| Rule-oracle degeneracy gap | 0.3401 | **0.3507** |
| Agreement, rule vs outcome labels | 0.5221 | 0.5452 |
| corr(days, label): rule / outcome | 0.6074 / 0.0256 | 0.6131 / 0.0746 |

## 3. Effect of the evaluation protocol on the same dated rows

| Protocol on dataset v2 | Test AUC |
|---|---|
| Source-row order 60/20/20, legacy scaler (the v1 protocol) | 0.6563 |
| Source-row order 60/20/20, train-fitted scaler | 0.6563 |
| Random shuffle 60/20/20, 20 seeds | **0.6456 ± 0.0056** (range 0.6351–0.6558) |
| Chronological, no purge, no embargo | 0.6346 |
| Chronological, purged and embargoed, legacy scaler | 0.6338 |
| **Chronological, purged and embargoed, train scaler (primary)** | **0.6338** |

Interpretation:
- **Moving from random to chronological evaluation lowers AUC by about 0.012**, roughly 2 standard deviations of split-to-split noise. Random splitting mixes market dates across partitions, and portfolios sharing a decision date share market features and the realised index move. A random split therefore partly tests on market states it trained on. The effect is real but modest.
- **The source-row-order split is not a temporal split.** On v2 its 0.6563 is one draw from the random-split distribution, near its upper end. A single row-order split overstates both the level and the precision of out-of-sample AUC.
- **Purging and embargo change AUC by less than 0.001** at this horizon. Embargo sensitivity: 0, 10, 21 and 42 sessions give 0.6345, 0.6338, 0.6331 and 0.6320. Few rows straddle a boundary relative to the size of each partition, so the methodological guarantee comes at almost no cost in sample size or AUC.
- **The scaler defect has no measurable effect on discrimination** for logistic regression. Legacy and train-fitted scalers give identical test AUC to four decimals. AUC is invariant to positive affine rescaling at the optimum, apart from the L2 penalty. The defect was a provenance and contract problem, now fixed, not an accuracy problem.

## 4. Regime dependence

| Test year | AUC |
|---|---|
| 2023 | 0.6197 |
| 2024 | 0.6448 |
| 2025 | 0.6008 |
| 2026 (to Jul) | 0.6195 |

Walk-forward fold AUCs range from 0.5949 (2025) to 0.6926 (2021). The between-year spread, with standard deviation 0.0246, is four times the random-split noise. Out-of-sample performance depends on the market regime. A single test-period AUC should not be read as a stable property of the detector.

## 5. Model comparison under the corrected protocol

Nonlinear models still beat logistic regression, but by much less: RF +0.0125 AUC under v2 against +0.0301 under v1. Every model scores lower than its v1 value. The tree ensembles drop the most (RF −0.033, against LR −0.015). This v1-to-v2 comparison is confounded, though, because the dataset changed as well as the protocol. It is consistent with ensembles exploiting date-specific structure that row-order splits reward, but it does not establish that. A within-v2 random-split RF run would be needed to separate the two effects; I did not run one. LR remains the federation-compatible choice. Its accuracy cost relative to RF is now 0.0125 AUC.

## 6. Rule-oracle degeneracy is robust to the correction

A classifier trained on the legacy heuristic's labels, using the same dated rows, features and chronological split, scores 0.9845 test AUC, against 0.6338 on outcome labels: a gap of **0.3507**. The heuristic itself, scored against outcome labels on the test partition, reaches only 0.5072 AUC, essentially chance. The calendar rule reaches 0.5239 and the band rule 0.4886. The paper's central claim survives the methodological correction intact.

## 7. Contract v2

`packages/model-contract/feature-spec.json` is now `featureVersion` 1 (formulas unchanged), `scalerVersion` 2 (train-only), `modelVersion` 2 and `labelVersion` 2, with a `provenance` block (dataset SHA-256, split, label definition). `parity-fixtures.json` was regenerated by `research/scripts/make_contract.py`.

Runtime enforcement:
- The platform now reads its contract from the spec rather than a hard-coded copy.
- The model service refuses `POST /weights` without the active triple (HTTP 409).
- `POST /train/dataset` trains on the dated corpus's train partition. A test confirms it reproduces the research test AUC to 4 decimals.
