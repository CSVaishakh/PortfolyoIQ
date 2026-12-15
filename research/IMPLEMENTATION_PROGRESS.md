# Implementation progress

Resume from here if execution is interrupted. Newest entries go at the bottom of each phase.

## Phase 0 — Audit and baseline ✅
- [x] Repository audit → `research/IMPLEMENTATION_AUDIT.md`
- [x] Research venv `research/.venv`. It uses the same pins as the model service, plus matplotlib and pytest.
- [x] Baseline reproduced → `research/experiments/phase0_baseline/results.json` (117/117 scalars identical to `paper/figures/results.json`)
- [x] Baseline tests: model-service 12/12; react-client 52/52; platform 58 pass + 1 skip (needs Postgres)

### Key decisions taken during the audit
- **D1.** The 30k generator is absent from every branch, so the corpus cannot be dated. I rebuild the generator in `research/pfiq/generator.py` from the documented methodology (paper §III-B, Tables T3/T4, FACTS §8b). It is a reconstruction, not a bit-exact copy: the v1 (undated) and v2 (dated) results are reported separately.
- **D2.** Feature formulas stay unchanged (`featureVersion` 1). The scaler is refit on the train partition (`scalerVersion` 2), and the model and label move to version 2.
- **D3.** The two generator modes are `factor` (Phase 1/2, the original methodology) and `constituent` (Phase 3/4, real stock returns with point-in-time membership).

## Phase 1 — Temporal validation ✅
- [x] Market features are a port of `marketData.ts`, tested at 1e-12 against the TS code (`tests/test_features_parity.py`).
- [x] Dated generator, factor mode (`pfiq/generator.py`). Dataset v2 has SHA-256 c34055d7…; the model-service copy is `apps/model-service/dataset-v2.csv`.
- [x] Chronological split with purge and embargo (`pfiq/splits.py`): purged 411 rows, embargoed 170.
- [x] Train-only scaler and contract v2 (scaler 2, model 2, label 2). Fixtures regenerated (`scripts/make_contract.py`). The platform reads the spec; the model service enforces the triple.
- [x] Leakage audit → `reports/phase1_leakage_audit.md`. Tests: 18 research, 20 model-service, 61+1 platform, 52 client, all green.
- [x] Report → `reports/phase1_temporal_report.md`. Corrected LR test AUC 0.6338 against 0.6489 for v1; random split 0.6456 ± 0.0056; rule gap 0.3507.
- Membership data for Phase 3 was built early: `data/reference/nifty50_pit.json` (47 changes, exactly 50 members per period). Prices: 87/94 symbols, 96.4% member-session coverage.

## Phase 2 — Federated ✅
- [x] `pfiq/lr.py` defines a shared objective J = mean log-loss + (λ/2)‖w‖², with λ = 1/(C·n). Its optimum is exactly sklearn's LR(C) (L-BFGS, tested). FedAvg's Σ n_k/n F_k equals J.
- [x] `pfiq/federated.py`:
  - 5 profile clients; IID, profile and Dirichlet(α) partitions
  - federated scaler built from sufficient statistics
  - FedAvg with participation sampling, local minibatch SGD, L2 delta clipping, contract validation, minimum-participant activation and round telemetry
  - heterogeneity measured as G²
- [x] Tests: `tests/test_federated.py` (11). One checks that FedAvg with full-batch single steps equals centralized GD at 1e-12.
- [x] Experiment → `experiments/phase2_federated/` (3 seeds, sweeps, attack, stale contract). Report: `reports/phase2_federated_report.md`. Security/privacy statement: `docs/SECURITY_AND_PRIVACY.md`.
- Result: FedAvg matches centralized under IID and profile splits (0.624). Local-only training degrades sharply as α falls. Clipping limits but does not stop a sign-flip attacker. **No formal privacy guarantee is claimed.**

## Phase 3 — Simulation realism ✅
- [x] Constituent mode: real adjusted closes of point-in-time members, trailing shrunk covariance, no simulated noise or reversion. Dataset v3 has SHA-256 9e33f09f….
- [x] Sensitivity over A ∈ {0, 10, 25, 45, 75, 100} × c ∈ {10, 20, 35, 50} bps. Transfer table. Factor ↔ constituent cross-evaluation.
- [x] `docs/DATA_PROVENANCE.md`; `reports/phase3_simulation_report.md`; figure `p3_sensitivity`.
- [x] Tests: `tests/test_constituent.py` (6), including a feature-invariance check under corruption of future prices.
- Result: test AUC is 0.624 on real returns against 0.634 on factor returns. At A = 0, real-return AUC is about 0.53: the predictability of the return term comes from the simulator. Predictability rises with A, which is quasi-mechanical (the variance term is known at d).

## Phase 4 — Backtesting ✅
- [x] `pfiq/backtest.py`:
  - execution engine: signal at close, trade on the next session's close, exact proportional cost
  - strategies A / B / C / C′ / D
  - metrics and bootstrap
- [x] Tests: `tests/test_backtest.py` (10), covering the cost identity, one-session lag, no look-ahead, threshold extremes and the band-rule degeneracy.
- [x] Added C′ `target_band` (Σ|w − t| > 0.20): the paper's band rule C is degenerate for unequal targets, because it measures drift from *equal* weight. C is kept as specified and C′ is added as a well-posed comparator.
- [x] Full run (about 4 min), figures `p4_*`, report `reports/phase4_backtesting_report.md`.
- Result: D (θ 0.65, validation-selected) Sharpe 0.599 against calendar 0.599, target band 0.602, buy & hold 0.581. D's costs are 23 % of the calendar rule's. No D comparison is significant under the time-block bootstrap. D at p ≥ 0.5 rebalances 362 times and underperforms.

## Phase 5 — Paper and docs ✅
- [x] Browser trainer objective aligned with the server (`apps/react-client/ts-model/logisticRegression.ts`). The L2 penalty is now 1/(2Cn); before, it was 2n times too strong. Test: `apps/react-client/lib/localObjective.test.ts`, checked to fail with the old penalty.
- [x] Paper corrected in place in the repository's `paper/` (title and authors unchanged; abstract, sections and results rewritten; 7 pages). Tables and in-text numbers are generated by `paper/scripts/make_tables.py` (93 macros, 7 tables). The architecture figure was replaced with v2. The pre-revision manuscript is in git history (commit deadb70). The earlier separate draft in `research/paper/` was removed at the user's request.
- [x] Docs: `research/README.md`, `docs/{METHODOLOGY, DATA_PROVENANCE, FEDERATED_LEARNING, SECURITY_AND_PRIVACY, MODEL_EVALUATION, REPRODUCTION, KNOWN_LIMITATIONS}.md`. Root `README.md` updated.
- [x] Final report `reports/FINAL_IMPLEMENTATION_REPORT.md`.
- [x] All suites green: research 45, model-service 20, platform 61 + 1 skipped, client 53; tsc clean.
