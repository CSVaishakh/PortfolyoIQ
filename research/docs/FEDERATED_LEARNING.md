# Federated learning: protocol, simulation, deployment status

## Objective

Every participant minimizes the same function:

```
J(θ) = (1/n) Σ log-loss + (λ/2)‖w‖²,   λ = 1/(C·n)
```

With client sizes n_k and the same λ, Σ (n_k/n)·J_k = J. FedAvg's fixed point is
therefore the centralized optimum, and that optimum equals scikit-learn's
`LogisticRegression(C)`.

| Runtime | How it optimizes J | Tested by |
|---|---|---|
| Model service (server) | scikit-learn L-BFGS | `research/tests/test_lr.py` (`fit_exact` ≡ sklearn) |
| Research simulation | minibatch SGD (`pfiq/lr.py: sgd_local`) | `research/tests/test_federated.py` (FedAvg ≡ centralized GD at 1e-12) |
| Browser (TF.js) | Adam, Keras L2 = 1/(2·C·n_k) | `apps/react-client/lib/localObjective.test.ts` (converges to the exact optimum) |

**Fixed in this upgrade.** The browser trainer used to add L2 = 1/C to a mean loss.
That penalty was 2n times too strong, so client and server optimized different
functions, and their average had no defined optimum.

## Round protocol (`pfiq/federated.py: run_fedavg`, mirrors `apps/platform-service/src/federated.ts`)

1. Sample ⌈q·K⌉ clients.
2. Each client warm-starts from θ_g and runs E local epochs of SGD (batch 64, lr 0.05/(1+0.02(r−1))).
3. Each client uploads Δ_k = θ_k − θ_g, n_k and its contract triple.
4. The server rejects contract mismatches and non-finite updates.
5. The server clips: Δ_k ← Δ_k · min(1, L/‖Δ_k‖), with L = 5 (the platform constant).
6. The server applies the sample-weighted mean of the clipped deltas, but only if at least 2 valid updates arrived.
7. The server validates the result and activates it; every round is logged.

The scaler comes from client sufficient statistics and equals the pooled train
scaler exactly.

## Results (details in `reports/phase2_federated_report.md`)

| Finding | Value |
|---|---|
| IID / profile FedAvg vs centralized test AUC | 0.6241 / 0.6240 vs 0.6241 |
| Dirichlet α = 0.1 | FedAvg 0.6101 ± 0.0200; local-only 0.5286 |
| Rounds to objective gap ≤ 1e-3 (IID) | 6 |
| Communication, 200 rounds × 5 clients | 0.39 MB up, 0.37 MB down (JSON) |
| Sign-flip attacker (×20), clip L = 5 / 0.25 | AUC 0.5107 / 0.5552. **Not robust.** |
| Stale-contract client | rejected in 50 of 50 rounds |

## Deployment status

The platform implements steps 4–7. Aggregation is **disabled by default**
(`FEDERATED_AGGREGATION_ENABLED=false`), and browser contributions are
**paused** (`FEDERATED_CONTRIBUTIONS_ENABLED=false`). The browser has no
outcome-labeled local data: a user's single current portfolio has no forward
label yet. Turning contributions on would need:
- a source of local outcome labels, which requires the passage of time;
- robust aggregation;
- secure transport and authentication of the update path.

See `docs/SECURITY_AND_PRIVACY.md`.
