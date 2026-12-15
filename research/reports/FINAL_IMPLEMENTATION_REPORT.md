# Final implementation report: research upgrade of PortfolioIQ

Date: 2026-12-15. Scope: Phases 0–5 of the upgrade brief. Nothing was committed
to git. The paper in `paper/` was corrected in place (title kept); its
pre-revision version remains in git history.

## 1. Summary

The rebalancing-necessity detector was re-evaluated under a temporally valid
protocol, a real federated simulation, real-price data and a portfolio
backtest. The detector is learnable and well calibrated, the rule-oracle
degeneracy finding holds, and FedAvg matches centralized training. **As a trading
rule, the detector does not significantly beat simple calendar or target-band
rebalancing.** It matches calendar-rule performance at about a quarter of the cost.
Several of the original paper's weaknesses were confirmed and fixed; two new
defects were found and fixed (§3).

## 2. Original against revised results

| Quantity | Original (reproduced exactly) | Revised |
|---|---|---|
| Split protocol | row order 60/20/20, undated | chronological 2011–19 / 2020–22 / 2023–26, purge + 10-session embargo |
| Scaler | legacy 5k-row corpus | train partition only (`scalerVersion` 2) |
| LR test ROC-AUC | 0.6489 [0.6342, 0.6622] (i.i.d. bootstrap) | **0.6338 [0.6208, 0.6479]** (date-block bootstrap), factor corpus v2 |
| — with real returns (corpus v3) | — | **0.6238 [0.6061, 0.6395]** |
| Test ECE / Brier | 0.0214 / 0.2336 | 0.0131 / 0.2348 (v2); 0.0348 / 0.2400 (v3) |
| Rule-oracle degeneracy gap | 0.3401 | 0.3507 (v2), 0.3629 (v3) |
| Random forest − LR | +0.0301 AUC | +0.0125 AUC |
| Walk-forward AUC 2015–25 | — | 0.6338 ± 0.0246 (range 0.595–0.693) |
| Federated evaluation | none ("not evaluated") | IID / profile FedAvg 0.6241 / 0.6240 vs centralized 0.6241; Dir(0.1) 0.6101 vs local 0.5286 |
| Robustness | not evaluated | clipping does **not** stop a ×20 sign-flip client (AUC 0.511 at L = 5) |
| Portfolio backtest | none | Sharpe 0.599 (D) vs 0.599 (calendar), 0.602 (target band), 0.581 (buy & hold); no D comparison significant under the time-block bootstrap |

Negative or qualifying results, reported as found:
1. Row-order and random splits inflate AUC by about 0.01–0.02.
2. With real returns and zero risk aversion, AUC is 0.527. The return-timing part of
   the label is near chance. The factor simulator gives 0.611 under the same
   setting, and its built-in reversion term is the most likely source of that
   extra 0.08 AUC.
3. The detector's skill is mostly risk reduction. The variance term is known at
   decision time.
4. Clipping is not robust aggregation.
5. The ML trading rule does not significantly outperform simple rules.
6. A p ≥ 0.5 threshold is a poor trading rule: 362 rebalances in 882 sessions.

## 3. Methodology changes (and why)

| Change | Reason | Where |
|---|---|---|
| Dated generator (every row on a real session; t₀, d, d+H recorded) | Temporal splitting is impossible on undated rows; the original generator source was missing (reconstructed, documented) | `pfiq/generator.py` |
| Chronological split + purge + embargo, leakage assertion | Forward-window labels overlap; row order is not time | `pfiq/splits.py`, `reports/phase1_leakage_audit.md` |
| Train-only scaler, contract v2 (feature 1 / scaler 2 / model 2 / label 2), regenerated parity fixtures | Scaler came from a different corpus; versions were hard-coded in the platform | `packages/model-contract/*`, `scripts/make_contract.py` |
| Platform reads versions from the spec; model service validates the contract triple (409) and trains on the `split` column | Incompatible models must be rejected, not averaged | `apps/platform-service/src/model-contract.ts`, `apps/model-service/app/main.py` |
| Shared objective J = mean log-loss + (1/(2Cn))‖w‖² across server, simulation and **browser** | Browser L2 was 2n times too strong, so client and server optimized different functions (**defect found and fixed**) | `pfiq/lr.py`, `apps/react-client/ts-model/logisticRegression.ts` |
| Point-in-time NIFTY 50 membership + real adjusted closes ("constituent" mode) | Survivorship (current constituents) and simulated returns | `scripts/build_membership.py`, `scripts/fetch_constituent_prices.py`, `pfiq/universe.py` |
| Backtest with next-session execution, exact cost equation, validation-selected frozen threshold, time-block bootstrap | Classification metrics are not investment performance; portfolio-days are not independent | `pfiq/backtest.py`, `experiments/phase4_backtesting/run.py` |
| Added comparator C′ (target-relative band) | The paper's band rule measures drift from *equal* weight and fires every session for unequal targets (**defect found**, documented and tested) | `pfiq/backtest.py`, `tests/test_backtest.py` |

## 4. Tests

| Suite | Before | After | Command |
|---|---|---|---|
| research (pytest) | — | **45 passed** | `cd research && .venv/bin/python -m pytest tests -q` |
| model-service (unittest) | 12 | **20 passed** | `cd apps/model-service && npm test` |
| platform-service (node --test) | 58 + 1 skipped | **61 passed + 1 skipped** (needs Postgres) | `cd apps/platform-service && npm test` |
| react-client (node --test) | 52 | **53 passed** | `cd apps/react-client && npm test` |
| TypeScript type check | clean | clean (platform, client) | `npx tsc --noEmit -p .` |

The new tests cover:
- feature parity with the production TypeScript at 1e-12;
- features invariant to corrupting future prices (both generator modes);
- purge, embargo and leakage rejection;
- LR exact optimum equal to sklearn's;
- FedAvg equal to centralized GD at 1e-12;
- federated scaler equal to the pooled scaler;
- stale-contract rejection;
- clipping bounds;
- point-in-time membership, with no symbol substitution;
- backtest cost identity, one-session lag, no look-ahead, and the band-rule degeneracy;
- the model service's train-only scaler and contract validation;
- the platform reading its contract from the spec;
- the browser trainer converging to the shared objective's exact optimum (checked to fail with the old penalty).

## 5. Files changed outside `research/`

- `apps/model-service/app/main.py`: trains on `dataset-v2.csv` with chronological partitions, validates the contract triple, and returns the contract with weights.
- `apps/model-service/dataset-v2.csv` (new, 6.3 MB): dated serving corpus with a `split` column.
- `apps/model-service/tests/test_contract_v2.py` (new).
- `apps/platform-service/src/model-contract.ts`, `src/routes/model.route.ts`: contract read from the spec and sent with weights.
- `apps/platform-service/tests/contract.test.ts` (new).
- `apps/react-client/ts-model/logisticRegression.ts`: penalty aligned to the shared objective; configurable batch size.
- `apps/react-client/lib/localObjective.test.ts` (new).
- `apps/react-client/lib/featureEngineering.ts`: comment only.
- `packages/model-contract/feature-spec.json`, `parity-fixtures.json`: regenerated (v2).
- `README.md`: dataset, label and layout sections.

Behaviour of the live app is unchanged. Its decision is the deterministic
economics engine. The model is a secondary signal; it now uses the v2 scaler and
coefficients. Federated contributions and aggregation remain off by default.

## 6. Remaining limitations

These are listed in full in `docs/KNOWN_LIMITATIONS.md`. The important ones:
- **Data.** Portfolios are synthetic. There is one market path, so the test
  period (882 sessions) cannot resolve strategy differences below about
  0.5 pp a year. Costs are a flat rate with no taxes or cash flows.
- **Sources.** Membership comes from Wikipedia, unverified against NSE. Seven
  delisted symbols have no prices (mild early-period survivorship).
- **Served model.** It is trained on the factor simulation and is miscalibrated on
  real-return data (ECE 0.117). It should be recalibrated, or retrained on the
  constituent corpus, before its probability is shown as such.
- **Federated learning.** No differential privacy, no secure aggregation and no
  robust aggregation. Clients are simulated. Browsers have no outcome-labeled
  local data, so contributions stay paused.
- **Paper references.** Five references added to the revised paper
  (López de Prado 2018; Hsu et al. 2019; Künsch 1989; Politis & Romano 1992;
  Guo et al. 2017) came from the reviser's knowledge, not from the original
  dossier. They should be checked against publisher records before submission.

## 7. Reproduction

```bash
# environment
cd research && uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements.txt && cd ..
PY=research/.venv/bin/python

$PY research/experiments/phase0_baseline/reproduce_baseline.py   # original paper, 117/117 scalars
$PY research/scripts/build_membership.py
$PY research/scripts/fetch_constituent_prices.py                 # network, once
$PY research/experiments/phase1_temporal/run.py
$PY research/scripts/make_contract.py                            # rewrites contract + dataset-v2.csv
$PY research/experiments/phase2_federated/run.py
$PY research/experiments/phase3_simulation/run.py
$PY research/experiments/phase4_backtesting/run.py
$PY research/scripts/make_figures.py all
$PY paper/scripts/make_tables.py && (cd paper && latexmk -pdf paper.tex)
```

Full details: `docs/REPRODUCTION.md`. Per-phase reports: `reports/phase1_*.md`,
`phase2_federated_report.md`, `phase3_simulation_report.md`,
`phase4_backtesting_report.md`. Corrected paper: the repository's `paper/paper.pdf` (7 pages; title unchanged, content revised in place; the pre-revision version is in git history).
