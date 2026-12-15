# Security and privacy: what the federated design does and does not provide

This document separates properties that are often conflated. It applies to the platform (`apps/platform-service/src/federated.ts`) and to the research simulation (`research/pfiq/federated.py`).

| Property | Status | Evidence / reasoning |
|---|---|---|
| **Data locality** | ✅ Provided by design | Holdings and feature rows are computed and kept in the browser (or the client process in the simulation). The platform stores coefficient vectors, an intercept, a self-reported sample count and contract versions, nothing else. |
| **Model-update sharing instead of data sharing** | ✅ Provided | Each round transmits 13 parameters, n_k and the contract triple (about 386 B as JSON). |
| **Leakage through the federated scaler** | ⚠️ Disclosed | The training scaler is computed from aggregated client sufficient statistics (n, Σx, Σx²). With few clients these reveal each client's per-feature mean and variance to the server. The product currently ships a fixed scaler instead. A deployment that computes it federatedly needs secure aggregation of the moments. |
| **Leakage through model updates** | ❌ Not protected | A logistic-regression update is a deterministic function of the client's data. With small local datasets, one round's update can reveal aggregate statistics (for example the local label rate through the intercept), and in the limit of a single row it can reveal that row. Nothing prevents this. |
| **Differential privacy** | ❌ Not implemented | No noise is added and no (ε, δ) accounting exists. I deliberately did not add DP as a checkbox: a meaningful implementation needs per-example clipping, calibrated noise, a privacy accountant, and a utility evaluation at stated ε. That remains future work. |
| **Secure aggregation** | ❌ Not implemented | The server sees every individual update in the clear. |
| **Protection against model inversion / membership inference** | ❌ Not evaluated and not claimed | — |
| **Protection against malicious clients** | ⚠️ Partial, measured as insufficient | L2 delta clipping bounds each client's per-round displacement, and a sample cap (n_k ≤ 10,000) limits claimed weight. Phase 2 shows one persistent client sending −20× updates drives global AUC from 0.624 to 0.511 at the shipped L = 5, and to 0.555 at L = 0.25. Robust aggregation is not implemented. Sybil resistance relies on account creation, which is not cryptographically controlled. |
| **Contract integrity** | ✅ Provided | Updates with a mismatched feature/scaler/model triple are rejected by the platform (HTTP 409) and by the model service. Phase 2 demonstrates rejection in every round for a stale client. |
| **Transport security** | Deployment-dependent | Caddy terminates TLS in the documented deployment. The internal model-service hop uses a shared static secret. |

**Wording rule for the paper.** "Model updates are shared instead of raw holdings. No formal privacy guarantee (differential privacy, secure aggregation) is provided or claimed."
