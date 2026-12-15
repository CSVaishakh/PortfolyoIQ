# Implementation Audit — PortfolioIQ research upgrade

Audit date: 2026-12-15. Repository state: `main` @ `deadb70` (clean tree).
I wrote this before changing any source file. Every statement below comes from
reading the code or running it, not from the paper.

---

## 1. Existing components

| Area | Location | Stack |
|---|---|---|
| Browser client (intake, features, inference) | `apps/react-client` | Next.js 16, TypeScript, TensorFlow.js |
| Platform API (auth, weight ledger, FedAvg core) | `apps/platform-service` | Express, Drizzle ORM, PostgreSQL |
| Model service (authoritative trainer, weights) | `apps/model-service` | FastAPI, scikit-learn 1.7.2 (Python 3.11 venv) |
| Shared model contract | `packages/model-contract/feature-spec.json`, `parity-fixtures.json` | JSON |
| Database schema + migrations | `packages/database` | Drizzle, 3 migrations |
| Paper + reproduction | `paper/` (`scripts/reproduce.py`, `make_figures.py`, LaTeX) | Python, LaTeX |
| Deployment | `infrastructure/`, `scripts/deploy/`, `.github/workflows` | systemd, Caddy, Docker Postgres, GitHub Actions |
| Market data | `apps/react-client/public/dataset/nifty50-15y.csv` | NIFTY 50 daily OHLCV, 3,706 rows, 2011-08-01 → 2026-07-31 |
| Training corpora | `apps/model-service/demo-dataset.csv` (30,000 rows), `dataset.csv` (5,000 rows, heuristic labels) | CSV |

## 2. Fully implemented components

- **12-feature contract**: shared by TS (`lib/featureEngineering.ts`, `lib/marketData.ts`) and Python (`app/main.py`), which both read the same `feature-spec.json`.
- **Cross-runtime parity tests**: Python asserts to 1e-12 (`tests/test_parity.py`). TS asserts to 1e-12, and to 1e-5 on the TF.js float32 path (`lib/modelParity.test.ts`).
- **FedAvg aggregation core** (`platform-service/src/federated.ts`): validates each row (shape, finiteness, contract triple), clips L2 deltas against the active model (L = 5), takes a sample-weighted mean, requires at least 2 participants, takes a round lock, pushes to the model service before persisting, and retries 3 times.
- **Contract gating** (`model-contract.ts`): mismatched rows are rejected with HTTP 409.
- **Target-relative rebalancing economics** (`lib/rebalanceEconomics.ts`): the product's primary decision engine. It is deterministic and separate from the ML model.
- **Baseline paper reproduction** (`paper/scripts/reproduce.py`).

## 3. Partially implemented components

- **Outcome-based labels.** The 30k dataset carries CE-gain labels (paper Eq. E23), but **the generator that produced it is not in the repository**. I searched every commit and every local and remote branch, and the generator source does not exist in any of them. The paper itself discloses that it "lives on an unmerged branch". The dataset therefore cannot be regenerated or extended.
- **Federated learning.** Aggregation exists, but:
  - It is disabled by default (`FEDERATED_AGGREGATION_ENABLED=false`).
  - It has never been experimentally evaluated.
  - The client (TF.js Adam, lr 0.05, batch 32, Keras L2 `1/C` on the *sum*-form kernel penalty) and the server (sklearn lbfgs, `C·Σloss + ½‖w‖²`) **optimise different objectives**. Averaging their coefficients has no defined optimum.
- **Contract versions are duplicated.** `platform-service/src/model-contract.ts` hard-codes `1/1/1` rather than reading `feature-spec.json`, so the two can drift apart silently.
- **The model service does not check contract versions.** `POST /weights` accepts any finite 1×12 vector.

## 4. Missing components

| Missing | Consequence |
|---|---|
| Decision dates on any training row | No chronological split is possible on the existing corpus |
| Dataset generator source | Phase 1 needs a rebuilt, documented generator |
| Temporal split, purging, embargo | Forward 21-day windows may straddle split boundaries |
| A scaler fitted on the training partition | The shipped scaler comes from the legacy 5k heuristic corpus |
| Federated simulation, IID/non-IID partitioning, a consistent local optimiser | No evidence for the FL contribution |
| Constituent-level price data and point-in-time membership | The holdings cross-section is purely synthetic |
| Portfolio path backtester and financial metrics | No Sharpe, Sortino, MDD or turnover can be reported |
| Transaction-cost and risk-aversion sensitivity | Robustness of the label is unknown |
| Temporal leakage tests | — |

## 5. Bugs and methodological issues

1. **Row-order split** (`main.py` `/train/dataset`, `reproduce.py`). The rows carry no dates. Rows from the same market period can land in both train and test, and a row's forward window can overlap test-period dates.
2. **Scaler provenance.** `feature-spec.json` was fitted on the 5k heuristic corpus. It is wrong for the 30k data: `num_stocks` |Δμ| = 3.95, `days` |Δσ| = 6.0. Its measured AUC cost is about 1e-4, so the defect is more methodological than numerical.
3. **Cross-validation** in `reproduce.py` is `KFold` without shuffling and without time awareness, over undated rows.
4. **`total_weight_drift` is computed against equal weight** (Σ|wᵢ − 1/N|), not against the investor's target weights, while the label is target-relative. This is a feature-definition limitation. I keep the formula unchanged so `featureVersion` stays 1, and document it.
5. **`portfolio_volatility`** is the cross-sectional dispersion of holding returns since purchase (Σ wᵢ (Rᵢ − R_p)²), not a time-series volatility. Its name overstates what it measures. Formula kept; documented.
6. **28 rows of `nifty50-15y.csv` have empty closes.** The TS parser silently drops them. Any Python market-feature code must do the same, or parity is lost.
7. **Optimiser mismatch** between the browser and the server (see §3). It matters only if federation is ever enabled.
8. **The negative-control and paper scripts write into `paper/figures/results.json`.** Re-running them would overwrite the published numbers. The baseline here was therefore re-run into `research/experiments/phase0_baseline/`.

## 6. Dependencies and execution

- Python model service: `apps/model-service/.venv` (3.11; sklearn 1.7.2, numpy 2.2.6, pandas 2.3.3, scipy 1.15.3).
  Tests: `cd apps/model-service && .venv/bin/python -m unittest discover -s tests -t .`
- Research environment (new, isolated so production pins are untouched): `research/.venv`. It uses the same pins plus matplotlib 3.10.0 and pytest 8.3.4 (`research/requirements.txt`).
- TS tests: `cd apps/react-client && bun run test`; `cd apps/platform-service && bun run test`.
- Hardware observed: 16 CPU threads, **7 GB RAM with swap already full**, shared with another training job. All experiments are designed to be memory-light (30k–60k rows, float64, no pooled copies).
- Network: Yahoo Finance chart API reachable (adjusted daily closes); stooq is blocked by a JS challenge; Wikipedia reachable.

### Baseline test status (before any change)

| Suite | Result |
|---|---|
| model-service (unittest) | 12 / 12 pass |
| react-client (node:test) | 52 / 52 pass |
| platform-service (node:test) | 58 pass, 1 skipped (needs live PostgreSQL) |

### Baseline experiment (before any change)

`research/experiments/phase0_baseline/reproduce_baseline.py` is a byte-identical copy of `paper/scripts/reproduce.py`, except for its output path and a frozen copy of the v1 spec. Its output, `results.json`, matches `paper/figures/results.json` on **all 117 scalar metrics, with 0 mismatches**: LR test AUC 0.6489, CV 0.6519 ± 0.0094, RF 0.6790, GB 0.6743, rule-label AUC 0.9890, gap 0.3401, ECE 0.0214. The baseline is fully reproducible.

## 7. Proposed implementation changes

1. **New research package `research/pfiq/`** (Python, numpy/scipy/sklearn), containing:
   - Market features, bit-compatible with `marketData.ts`.
   - A rebuilt, documented **dated generator**, in two modes: `factor`, which reconstructs the paper's documented methodology, and `constituent`, which uses real NIFTY 50 constituent returns under point-in-time membership.
   - The CE label, with configurable cost and risk aversion.
   - Chronological split with purging and embargo.
   - A numpy logistic regression with one explicit objective, shared by centralized, local and federated training.
   - Federated simulator.
   - Backtester and financial metrics.
2. **Contract v2.** I keep `featureVersion=1`, because the formulas are unchanged. I bump `scalerVersion→2` (fitted on the train partition only) and `modelVersion→2` (new dataset and label). `labelVersion` becomes 2. Parity fixtures are regenerated by a committed script.
3. **The platform reads contract versions from `feature-spec.json`**, so there is one source of truth.
4. **The model service** rejects weights whose contract triple does not match, and `/train/dataset` uses the dated dataset with the chronological split.
5. **Paper.** The original `paper/` stays untouched. The revised paper goes in `research/paper/`. *(Superseded on user instruction: the paper was corrected in place in `paper/`, keeping its title; the original is in git history.)*

## 8. Potential breaking changes

- **Scaler/model version bump.** Every stored v1 user and global weight row becomes contract-incompatible (HTTP 409), and the browser falls back to the rule reference until a v2 model is seeded. This is the intended behaviour of the contract mechanism.
- `POST /weights` on the model service will require contract fields. I update the platform push in the same change.
- `demo-dataset.csv` stays in place, for baseline reproduction only. A new dated corpus is added beside it. The seeding route switches to the new corpus.
