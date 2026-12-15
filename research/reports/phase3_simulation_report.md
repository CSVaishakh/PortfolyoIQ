# Phase 3: Realistic simulation (point-in-time constituents)

Reproduce:
```
research/.venv/bin/python research/scripts/build_membership.py          # PIT membership (offline, from the saved snapshot)
research/.venv/bin/python research/scripts/fetch_constituent_prices.py  # network: Yahoo; cached after first run
research/.venv/bin/python research/experiments/phase3_simulation/run.py
research/.venv/bin/python research/scripts/make_figures.py phase3
```
- Config: `research/configs/phase3_simulation.json`
- Outputs: `research/experiments/phase3_simulation/{results.json, tables/sensitivity.csv, tables/transfer.csv, run_meta.json, console.txt}`
- Figure: `research/figures/p3_sensitivity.pdf`
- Data sources and hashes: `research/docs/DATA_PROVENANCE.md`

## 1. What changed and why

The original generator (and the Phase 1 v2 "factor" corpus, which reconstructs
it) does not use the stocks' real return paths:
- **Holdings** are drawn from a fixed list of current names, each with a SHA-256-derived beta.
- **Drift** over the holding span comes from the *real index* return times beta, plus simulated sector and idiosyncratic shocks.
- **Forward returns** are built the same way and add a **regime-dependent reversion term** κ·(r − r_p). This term makes recent winners underperform under stress by construction.

That design has two consequences:
1. **Survivorship.** The universe is today's constituents, applied to 2011–2026.
2. **Built-in predictability.** Part of what the classifier learns is the simulated reversion term, not a property of markets.

Phase 3 adds a second generator mode, `constituent` (`research/pfiq/generator.py`):

| | factor (v2, Phases 1–2) | constituent (v3, Phases 3–4) |
|---|---|---|
| Universe | fixed current list | **point-in-time** NIFTY 50 members at the drift-start date t₀ (Wikipedia change table, 47 changes, 50 members per period) |
| Drift over [t₀, d] | β·index + simulated shocks | **realised adjusted-close returns** of each holding |
| Forward returns over (d, d+21] | β·index + shocks − reversion κ | **realised adjusted-close returns** |
| Ex-ante variance | factor model σ_h² | **trailing 126-session covariance** known at d, shrunk 30 % to its diagonal, ×H |
| Simulated noise | yes | **none** |

The features, basket profiles (paper Table T3), label definition (E23,
A = 45, c = 35 bps, H = 21), split and model are unchanged. The only thing that
changes is the source of the returns.

**Universe at the drift-start date.** Holdings are sampled from the
point-in-time members at t₀ that have a valid price on t₀. This uses only
information known at t₀: no filtering on later availability, which would be
look-ahead. If a holding stops trading later (delisting or suspension), it is
carried at its last price, which treats it as cash. A member without any price
history is never replaced by another stock: it is simply not eligible. On average
48.2 members are eligible per session (minimum 43). Seven symbols that were
later delisted (CAIRN, HDFC, IDFC, JPASSOCIAT, RANBAXY, RELCAPITAL, STER) have
no retrievable history. This leaves mild survivorship bias in 2011–2016; see
DATA_PROVENANCE §3.

## 2. Results at the paper's operating point (A = 45, c = 35 bps)

Logistic regression, C = 1, train-only scaler, chronological split
(train 2011–2019 / validation 2020–2022 / test 2023–2026, purge + 10-session
embargo). The 95 % CI is a date-block bootstrap with 500 resamples over decision dates.

| Metric | factor v2 | constituent v3 |
|---|---|---|
| Rows (train / val / test) | 15,986 / 6,155 / 7,278 | 16,109 / 6,112 / 7,250 |
| Positive rate (train / val / test) | 0.569 / 0.620 / 0.540 | 0.429 / 0.561 / 0.464 |
| Validation ROC-AUC | 0.654 | 0.757 |
| **Test ROC-AUC** | **0.634 [0.620, 0.649]** | **0.624 [0.606, 0.640]** |
| Test accuracy | 0.598 | 0.599 |
| Test precision / recall | 0.619 / 0.669 | 0.587 / 0.460 |
| Test F1 | 0.643 | 0.516 |
| Test MCC | 0.187 | 0.186 |
| Test Brier | 0.235 | 0.240 |
| Test ECE | 0.013 | 0.035 |
| Rule-label AUC (paper heuristic) | 0.985 | 0.987 |
| Degeneracy gap (rule − E23) | 0.351 | 0.363 |
| Factor-v2 model applied to v3 test | — | AUC 0.613, ECE 0.117 |

Findings:
- **Discrimination survives the move to real returns, at a similar level.**
  Test AUC drops by 0.010, and the confidence intervals overlap.
- **Calibration does not transfer.** Applied to constituent data, the
  factor-trained model has ECE 0.117 (versus 0.035 when retrained). Its predictions
  are systematically too positive, because the factor corpus has a higher base
  rate (0.57 versus 0.47). A model trained on the simulator should not be served
  with probability semantics on real data without recalibration.
- **Validation and test disagree in constituent mode** (0.757 versus 0.624).
  The validation period (2020–2022) includes the COVID crash and recovery. In those
  years cross-sectional dispersion is large and the variance term of E23 dominates
  (see §3). That is a regime effect, not a leak: the split, purge and embargo are
  identical to Phase 1, and the leakage tests pass. It does mean that
  validation-based model selection in later phases is selecting on a
  non-representative regime.
- **The learned signal differs.** The largest standardized coefficients are:
  - factor: portfolio_return +0.60, market_drawdown_90d −0.16, top3 −0.16, market_volatility_30d +0.14
  - constituent: portfolio_return +0.90, days_since_last_rebalance −0.32, portfolio_volatility −0.15

  Market-regime features matter in factor mode because the simulated reversion
  term is driven by them. With real returns they carry almost no weight.

## 3. Sensitivity to risk aversion and transaction cost

The label was recomputed from the stored CE components for
A ∈ {0, 10, 25, 45, 75, 100} × c ∈ {10, 20, 35, 50} bps, and the LR was retrained
for each pair (`tables/sensitivity.csv`, figure `p3_sensitivity`).
Results at c = 35 bps:

| A | factor test pos. rate | factor test AUC | constituent test pos. rate | constituent test AUC | constituent val AUC |
|---|---|---|---|---|---|
| 0 | 0.476 | 0.611 | 0.463 | **0.527** | 0.552 |
| 10 | 0.493 | 0.595 | 0.462 | 0.533 | 0.609 |
| 25 | 0.516 | 0.599 | 0.466 | 0.589 | 0.711 |
| 45 | 0.540 | 0.634 | 0.464 | 0.624 | 0.757 |
| 75 | 0.565 | 0.682 | 0.473 | 0.652 | 0.776 |
| 100 | 0.577 | 0.703 | 0.473 | 0.671 | 0.780 |

Findings:
- **With real returns and A = 0 (pure return-chasing net of cost), the task is
  close to unpredictable:** test AUC 0.52–0.53 at every cost level. The
  factor corpus gives 0.60–0.62 at A = 0, and that gap is the predictability
  created by the simulated reversion term. **This is the most important negative
  result of Phase 3.** The features carry little information about whether
  the *return* component of rebalancing will pay off over the next 21 sessions.
- **AUC rises steadily with A** because the variance component
  A[Var(w) − Var(t)] is computed from a covariance that is *known at d*. As A grows,
  the label is increasingly a deterministic function of the current weights and
  trailing risk. Part of the "predictability" at A = 45 is therefore
  quasi-mechanical: the classifier approximates a quantity that could be computed
  directly. That is consistent with the paper's goal (risk-adjusted necessity), but
  the AUC should not be read as evidence of forecasting skill.
- **Cost mainly shifts the base rate**, not discrimination. In factor mode, going
  from 10 to 50 bps lowers the test positive rate by about 0.10 and changes AUC by
  less than 0.03 at A ≥ 45. In constituent mode the positive rate moves by about
  0.04 and AUC by less than 0.01.
- **Transfer** (`tables/transfer.csv`): a model trained at (A = 45, c = 35 bps)
  scores AUC about 0.45–0.50 on A = 0 labels in both modes, and 0.68 on A = 100
  labels. It is a risk-reduction detector, not a return forecaster.

## 4. Limitations specific to this phase

- Membership comes from Wikipedia and has not been verified against NSE circulars.
  Seven delisted symbols have no prices, so a small amount of survivorship bias
  remains in early years.
- Yahoo adjusted closes are unaudited and can be revised. The version used is
  pinned by hash.
- The portfolios are synthetic baskets of index members. No real investor
  holdings are used.
- Cost is a flat proportional rate. No spread, depth or impact data are
  available, so the cost does not depend on trade size or liquidity.
- One corpus seed per mode. Phase 2 established seed-to-seed s.d. of about 0.001–0.005
  in AUC on the factor corpus. The constituent corpus is not re-seeded here, and the
  date-block CI is the reported uncertainty.

## 5. Status

Phase 3 deliverables:
- historical constituents with point-in-time membership
- improved generator (real drift and forward returns)
- cost scenarios 10 / 20 / 35 / 50 bps
- risk-aversion sensitivity
- sensitivity plot
- data provenance document (`docs/DATA_PROVENANCE.md`)
- this report

Tests: `research/tests/test_constituent.py` (6 tests). They check:
- 50 members in every period
- eligible names are always point-in-time members (at least 43), and missing symbols are not substituted
- determinism
- **features are bit-identical when every price after the decision date is corrupted**
- no reversion term in constituent mode, and relabel consistency

`test_temporal.py` covers split leakage, which is mode-independent.
