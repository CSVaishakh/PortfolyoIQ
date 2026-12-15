# Methodology (revised)

This document defines every quantity used in the research pipeline. Code
references point to `research/pfiq/`.

## 1. Decision problem

At the close of a real NIFTY 50 session *d*, a portfolio with target weights
*t* has drifted to weights *w* after τ trading sessions without a rebalance.
The detector predicts whether rebalancing **now** improves the investor's
net-of-cost certainty equivalent over the next H = 21 sessions.

**Label (paper E23, unchanged; `features.ce_components`, `features.ce_gain`).**

```
ΔCE(w, t, f) = (t − w)ᵀ f  +  A·[Var(w) − Var(t)]  −  c·‖t − w‖₁
y = 1{ΔCE > 0}
```

with A = 45, c = 0.0035, and f = realised forward returns over (d, d+H].
The three components are stored per row, so the label can be recomputed for any
(A, c) without regenerating the data (`generator.relabel`).

## 2. Features (contract `featureVersion` 1, unchanged)

There are twelve features, in a fixed order. They are defined in
`packages/model-contract/feature-spec.json`, ported in `pfiq/features.py` and
`pfiq/market.py`, and tested against the production TypeScript at 1e‑12:

| Feature | Definition |
|---|---|
| `num_stocks` | N |
| `max_stock_weight` | max wᵢ |
| `top3_concentration` | sum of the three largest weights |
| `total_weight_drift` | Σ\|wᵢ − 1/N\| (drift from equal weight, as shipped) |
| `portfolio_return` | Σ wᵢ Rᵢ since the last rebalance |
| `portfolio_volatility` | Σ wᵢ (Rᵢ − R_p)² (cross-sectional dispersion) |
| `sector_concentration` | max sector weight |
| `days_since_last_rebalance` | round(τ · 7/5) calendar days |
| `market_return_30d` | Cl_d / Cl_{d−30} − 1 |
| `market_volatility_30d` | population s.d. of the last 30 daily returns |
| `market_drawdown_90d` | (Cl_d − max₉₀) / max₉₀ |
| `market_trend` | 1{MA20 > MA50} |

Every feature uses information available up to and including the close of *d*.
This is tested by corrupting all data after *d* and checking that the features
are bit-identical (`tests/test_temporal.py`, `tests/test_constituent.py`).

## 3. Data generation (`pfiq/generator.py`)

Each row is one simulated decision **dated on a real session**. It records
t₀ (last rebalance), d (decision) and d+H (label end).
- τ ~ U{5, …, 170}; d is uniform over sessions with a full history and a full forward window.
- Basket profile, holdings count and log-normal target spread follow paper Table T3.

| Mode | Drift returns over [t₀, d] | Forward returns over (d, d+H] | Var(·) |
|---|---|---|---|
| `factor` (v2) | β·R_index + sector/idio shocks | β·R_index,fwd + shocks − κ(r − r_p) | factor model |
| `constituent` (v3) | realised adj. closes of PIT members | realised adj. closes | trailing 126-session cov., 30 % shrink to diagonal, ×H |

## 4. Splitting (`pfiq/splits.py`)

The split is chronological, by **decision date**:
- train: 2011–2019
- validation: 2020–2022
- test: 2023–2026

All boundaries are configurable.

- **Purge:** drop a row from an earlier partition if its label window
  (d, d+H] reaches the next partition's first session.
- **Embargo:** drop rows of a later partition whose decision date falls in the
  first E = 10 sessions of that partition.
- `assert_no_leakage` checks both conditions after every split. Removal counts
  are reported in each experiment's `split_report.json`.

## 5. Model (`pfiq/lr.py`)

The model is L2-regularised logistic regression on standardised features. The
objective is

```
J(θ) = (1/n) Σ ℓ(yᵢ, σ(θᵀzᵢ))  +  (λ/2)‖w‖²,   λ = 1/(C·n),  C = 1
```

The intercept is not penalised. The exact optimum (L-BFGS) equals sklearn's
`LogisticRegression(C)`. The scaler (μ, σ) is fitted on the **train partition only**
(`scalerVersion` 2). If σ < 1e‑9, the feature maps to 0.

## 6. Federated learning (`pfiq/federated.py`)

The federated objective is Σₖ (nₖ/n)·Fₖ(θ), where Fₖ is client k's J on its own rows
with the same λ. Its minimiser is the centralized optimum.

One round of FedAvg:
1. Sample a fraction q of the clients.
2. Each sampled client warm-starts from θ_g and runs E local epochs of minibatch
   SGD (batch 64, lr 0.05/(1 + 0.02·round)).
3. Each client sends Δₖ = θₖ − θ_g together with nₖ and its contract triple.
4. The server rejects updates with a contract mismatch or non-finite values.
5. The server clips each update: Δₖ ← Δₖ · min(1, L/‖Δₖ‖).
6. The server forms θ_g ← θ_g + Σ (nₖ/Σn) Δₖ, but only if at least 2 valid updates arrived.
7. The server validates the result, then activates it atomically.

The scaler is pooled from per-client sufficient statistics (n, Σx, Σx²). This is
exactly equal to the pooled train scaler.

## 7. Backtest (`pfiq/backtest.py`)

The backtest uses real adjusted closes of point-in-time members. Holdings are fixed
at the start of the backtest and are not reconstituted. A delisted holding is carried at
its last price. Shares are fractional, and the initial purchase is free and identical for
every strategy.
- **Timing:** a signal computed at the close of session x is executed at the close of x+1.
- **Cost:** V′ = V − c·Σ|tᵢV′ − vᵢ|, solved exactly by fixed-point iteration.

| Strategy | Rule |
|---|---|
| A | buy and hold |
| B | rebalance every 90 sessions |
| C | total_weight_drift > 0.20 ∧ max_stock_weight > 0.35 (paper rule) |
| C′ | Σ\|wᵢ − tᵢ\| > 0.20 (target-relative band, added comparator) |
| D | p(x) ≥ θ, where θ is chosen on a 2020–2022 validation backtest and frozen before test |

**Metrics** (`financial_metrics`): daily simple returns rₜ over T sessions;
252 sessions per year; constant risk-free rate rf (6 % p.a., also 0), converted
to a daily rate r_f,d = (1+rf)^(1/252) − 1, with excess returns eₜ = rₜ − r_f,d.
- annualised return = 252·mean(r)
- CAGR = (V_T/V_0)^(252/T) − 1
- volatility = √252·sd(r)
- Sharpe = √252·mean(e)/sd(r)
- Sortino = 252·mean(e) / (√252·√mean(min(eₜ, 0)²)), with the downside deviation taken over all days
- MDD = min over t of (V_t / max_{s≤t} V_s − 1), close-to-close
- Calmar = CAGR/|MDD|
- turnover = Σ over rebalances of traded value / pre-trade value (two-sided)
- costs in currency units for V₀ = 1
- validation objective = realised CE utility, 21·mean(r) − A·21·var(r)

**Inference.** Portfolio-days are not independent observations. Uncertainty is
reported in two ways:
1. a bootstrap **across portfolios** of paired per-portfolio metric differences.
   This is valid if portfolios are exchangeable. They share one price path, so this
   interval understates market-path risk.
2. a **circular block bootstrap over time** (block 21 sessions) of the daily return
   difference of the equal-weighted average portfolio. This accounts for serial
   dependence in the single realised market path.

## 8. Evaluation metrics (`pfiq/metrics.py`)

- **Classification:** ROC-AUC, PR-AUC, accuracy, precision, recall, F1, MCC, balanced accuracy, Brier score, and ECE (10 equal-width bins).
- **AUC uncertainty:** bootstrap over **decision dates** (block = all rows sharing a date). Rows that share a date share the market path, so they are not resampled independently.
