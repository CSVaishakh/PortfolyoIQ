# Phase 2 — Federated learning: experimental validation

Reproduce: `research/.venv/bin/python research/experiments/phase2_federated/run.py` (about 3.5 min on CPU).
Config: `research/configs/phase2_federated.json`. Outputs are in `research/experiments/phase2_federated/`:
- `runs.csv`: one row per run.
- `summary.json`: mean ± s.d. over seeds.
- `heterogeneity.json`
- `rounds/*.csv`: round-level logs for every run.

Figures: `research/figures/p2_*.pdf`.

## 1. Setup

**Clients.** Five simulated clients with 6,000 dated states each. Each client generates its own data with a different portfolio profile (factor mode, seed 20260900 + k):

| Client | Basket mix | Stock tilt | Elapsed range | Train / val / test rows | Train positive rate |
|---|---|---|---|---|---|
| conservative_diversified | whole-universe 35%, broad 45%, mid 20% | low beta (tilt −1.5) | 20–170 | 3244 / 1236 / 1396 | 0.561 |
| high_volatility | broad / mid / focused / single-sector | high beta (+2.0) | 5–170 | 3186 / 1272 / 1443 | 0.556 |
| concentrated | focused 35%, dominant 40%, single-sector 25% | none | 5–170 | 3193 / 1285 / 1422 | 0.543 |
| high_turnover | default mix | none | **5–30** | 3298 / 1209 / 1400 | 0.530 |
| mixed | default mix | none | 5–170 | 3221 / 1239 / 1426 | 0.573 |

**Partitions.** All use the same pooled 30,000 rows, so the centralized reference is identical across them:
- **IID:** a random re-deal of the pooled rows with the same client sizes; reshuffled per seed.
- **Non-IID (profiles):** each client keeps the data generated from its own profile.
- **Dirichlet(α):** rows grouped by (basket profile × label); each group is split across clients with proportions drawn from Dir(α·1). This creates feature and label skew, with α ∈ {0.1, 0.5, 1, 10}.

**Split.** One chronological split over the pooled rows (Phase 1 protocol, purged, 10-session embargo). The global test set is the union of client test rows (2023–2026).

**Scaler.** Built from aggregated client sufficient statistics (count, Σx, Σx²). It equals the pooled train scaler exactly (asserted in every run).

**Objective.** J(θ) = mean log-loss + (λ/2)‖w‖², with λ = 1/(C·n_train) and C = 1. Every client optimises its local mean loss with the same λ, so Σₖ (nₖ/n) Fₖ = J. The centralized reference is the exact L-BFGS optimum θ* of J.

**FedAvg main configuration.**
- 200 rounds, full participation, E = 1 local epoch, minibatch SGD (batch 64).
- Learning rate 0.05/(1 + 0.02·r), warm-started from the global model.
- L2 clipping of each client delta at L = 5 (the platform's `MAX_UPDATE_L2_NORM`).
- Sample-weighted mean; at least 2 participants; contract-triple check; activation only after every check passes.

**Repetition.** Seeds 1, 2 and 3 control IID re-dealing, client sampling and SGD order. Data generation is fixed.

**Independent local training.** Each client fits the exact optimum on its own data (λ_k = 1/(C·n_k)) and is evaluated on the global test set and on its own test rows.

**Correctness tests** (`research/tests/test_federated.py`, 11 tests):
- With full participation and one full-batch local step, FedAvg equals centralized gradient descent to 1e-12. This is the proof that the objective is consistent across tiers.
- Further checks cover convergence to θ*, clipping, contract rejection, the minimum-participant rule, malicious-update bounding, and federated-scaler exactness.

## 2. Main comparison (global test set, mean ± s.d. over 3 seeds)

| Approach | Partition | ROC-AUC | Accuracy | Precision | Recall | F1 | MCC | Brier | ECE |
|---|---|---|---|---|---|---|---|---|---|
| Centralized LR | (pooled; reference) | **0.6241** | 0.5888 | 0.5898 | 0.6416 | 0.6147 | 0.1763 | 0.2382 | 0.0165 |
| Local only | IID | 0.6201 ± 0.0013 | 0.5857 ± 0.0012 | 0.5881 | 0.6350 | 0.6100 | 0.1705 ± 0.0023 | 0.2390 | 0.0177 |
| FedAvg | IID | **0.6241 ± 0.0001** | 0.5892 ± 0.0002 | 0.5902 | 0.6417 | 0.6149 | 0.1771 ± 0.0004 | 0.2382 | 0.0162 |
| Local only | Non-IID (profiles) | 0.6009 | 0.5700 | 0.5767 | 0.6043 | 0.5886 | 0.1397 | 0.2469 | 0.0472 |
| FedAvg | Non-IID (profiles) | **0.6240 ± 0.0000** | 0.5890 ± 0.0001 | 0.5898 | 0.6429 | 0.6152 | 0.1766 ± 0.0003 | 0.2383 | 0.0161 |
| Local only | Dirichlet α=1 | 0.5663 ± 0.0035 | — | — | — | — | 0.0745 | 0.2842 | 0.1671 |
| FedAvg | Dirichlet α=1 | 0.6230 ± 0.0004 | — | — | — | — | 0.1625 | 0.2395 | 0.0322 |
| Local only | Dirichlet α=0.5 | 0.5449 ± 0.0115 | — | — | — | — | 0.0628 | 0.3165 | 0.2224 |
| FedAvg | Dirichlet α=0.5 | 0.6180 ± 0.0018 | — | — | — | — | 0.1397 | 0.2419 | 0.0459 |
| Local only | Dirichlet α=0.1 | 0.5286 ± 0.0032 | — | — | — | — | 0.0285 | 0.3911 | 0.3478 |
| FedAvg | Dirichlet α=0.1 | 0.6101 ± 0.0200 | 0.5737 ± 0.0200 | 0.5751 | 0.6597 | 0.6116 | 0.1468 ± 0.0393 | 0.2426 | 0.0353 |

The centralized model is deterministic (exact optimum), so its s.d. is 0. Full per-run metrics are in `runs.csv`.

Findings:
1. **Under IID and under the natural profile heterogeneity, FedAvg recovers the centralized model.** The AUC difference is ≤ 0.0001, and the objective gap falls below 10⁻³ by round 6 and to about 10⁻⁵ by round 200. This is the expected result for a convex objective whose client optima are close. It is not evidence that FedAvg *outperforms* centralized training; it does not.
2. **FedAvg degrades as heterogeneity increases**: −0.0011 AUC at α = 1, −0.0061 at α = 0.5, and −0.0140 ± 0.0200 at α = 0.1. At α ≤ 1 the objective gap plateaus above 10⁻³ (0.0017, 0.0055 and 0.0078) and does not reach the tolerance within 200 rounds. At α = 0.1 the results also vary strongly across seeds. This is the client-drift behaviour expected of FedAvg on non-IID data.
3. **Federation is always better than isolated training on the global task**, and the advantage grows with heterogeneity: +0.004 AUC under IID, +0.023 under profiles, and +0.08 under Dirichlet α = 0.1. Local models are also much worse calibrated (ECE up to 0.35).
4. **Local models are better on their *own* client's test data under profile heterogeneity** (mean client AUC 0.6349, against 0.6226 for FedAvg). This is a personalisation effect. Under Dirichlet skew, the very high own-client AUC (up to 0.86) reflects label skew within a client and should not be read as useful skill.

### Heterogeneity measured (seed 1)

| Partition | Gradient dissimilarity G² at θ* | Weighted label-rate deviation | Mean feature-mean shift (σ units) | Mean ‖θ_k* − θ*‖ |
|---|---|---|---|---|
| IID | 0.0007 | 0.009 | 0.04 | 0.27 |
| Non-IID (profiles) | 0.0093 | 0.013 | 1.25 | 0.73 |
| Dirichlet α=10 | 0.0031 | 0.026 | 0.20 | 0.46 |
| Dirichlet α=1 | 0.0671 | 0.110 | 0.59 | 1.33 |
| Dirichlet α=0.5 | 0.1713 | 0.173 | 0.46 | 2.86 |
| Dirichlet α=0.1 | 0.0856 | 0.134 | 1.08 | 5.05 |

The profile partition has large **feature** shift (1.25σ) but small **label** skew and low gradient dissimilarity. That is why FedAvg handles it easily: the clients disagree about *where* they sample, not about the *conditional relationship* between features and label. Dirichlet partitions add label skew, which drives up G² and the distances between local optima.

## 3. Convergence and protocol sweeps (mean of 3 seeds)

| Setting | IID: rounds to gap ≤ 10⁻³ | IID: final AUC | Profiles: rounds to gap ≤ 10⁻³ | Profiles: final AUC |
|---|---|---|---|---|
| Main (q=1, E=1, L=5) | 6.0 | 0.6241 | 6.0 | 0.6240 |
| Participation q = 0.6 (3 of 5) | 6.3 | 0.6241 | 9.3 | 0.6234 |
| Participation q = 0.4 (2 of 5) | 7.0 | 0.6236 | 11.7 ± 6.7 | 0.6230 |
| Local epochs E = 5 | 2.0 | 0.6241 | 2.0 | 0.6236 |
| Local epochs E = 10 | 1.0 | 0.6241 | 2.0 | 0.6234 |
| Clip L = 0.25 | 6.0 | 0.6241 | 6.0 | 0.6240 |
| Clip L = 0.05 | 12.0 | 0.6241 | 21.0 | 0.6238 |
| Clip L = 0.01 | 60.7 | 0.6239 | 114.0 | 0.6223 |

- **More local epochs** cut communication (1–2 rounds to tolerance instead of 6). Under non-IID data they leave a small residual bias (final gap 2×10⁻⁴ at E = 10, against 1×10⁻⁵ at E = 1): the classic communication–drift trade-off.
- **Partial participation** slows convergence and increases variance, more so under non-IID data.
- **Clipping** at L ≥ 0.25 never binds for honest clients, whose update norms are 0.02–0.24. Tighter clipping slows convergence roughly in proportion to 1/L.

## 4. Communication cost

Each participating client downloads the global model and uploads its model, sample count and contract triple. The payload is measured in the platform's JSON wire format:

| Quantity | Value |
|---|---|
| Upload per client per round | ≈ 386 B JSON (124 B as raw float64 + int) |
| Download per client per round | ≈ 366 B JSON (116 B raw) |
| Total for 200 rounds × 5 clients | 0.386 MB up, 0.366 MB down |
| Total to reach gap ≤ 10⁻³ (IID, 6 rounds) | ≈ 11.6 KB up, 11.0 KB down |
| Centralized alternative | every client uploads all raw rows, which the system is designed not to do |

Wall-clock time: centralized exact fit 0.05 s; 200 FedAvg rounds 1.85 s. The FedAvg time includes per-round telemetry (objective and AUC on pooled data); without telemetry, training is cheaper. Everything is single-process on CPU.

## 5. Robustness and contract enforcement

**Malicious client.** One client (`concentrated`, 20% of samples) sends θ_g − 20·Δ_k every round, on the profile partition:

| Clipping | Final global test AUC (no attacker: 0.6240) |
|---|---|
| None | 0.5194 |
| L = 5 (shipped platform constant) | 0.5107 |
| L = 0.25 | 0.5552 (peaks at 0.609 near round 15, then decays) |

- **Clipping does not protect against a persistent attacker.** The platform's L = 5 is 20–200 times larger than honest update norms, so it barely constrains an amplified update.
- A tight L limits the per-round push to 0.2·L. That still exceeds the honest pull near convergence, so the attacker wins over time.
- Clipping bounds *per-round influence*; it is not robust aggregation. Coordinate-wise median, trimmed mean or norm-adaptive clipping, with a stated threat model, would be required. None is implemented.

**Contract gating.** A client reporting `scaler_version` 1 had its update rejected in all 50 rounds, and the round still activated with the remaining 4 clients (test AUC 0.6205 after 50 rounds).

## 6. What is and is not established

- ✅ **Established for this simulation:**
  - FedAvg with a mathematically consistent local objective reaches the centralized optimum under IID and the five-profile non-IID split.
  - It degrades measurably under strong label skew.
  - It always beats isolated local training on the global task.
  - Communication cost is negligible.
- ❌ **Not established:**
  - Any advantage of FL over centralized training.
  - Privacy (see `docs/SECURITY_AND_PRIVACY.md`).
  - Robustness to adversarial clients.
  - Behaviour with real, independently held investor data.
  - The browser runtime's optimiser. The simulation uses minibatch SGD on the shared objective; the shipped TF.js client uses Adam with a differently scaled L2 term, which still has to be aligned before federation can be enabled.
