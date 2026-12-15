"""FedAvg correctness: aggregation arithmetic, clipping, contract gating,
and equivalence with centralized optimisation of the same objective."""

import numpy as np
import pytest

from pfiq.federated import (CONTRACT, Client, FedConfig, clip, federated_scaler, partition_dirichlet,
                            partition_iid, run_fedavg)
from pfiq.lr import Scaler, fit_exact, gradient, lam_for, objective


def _clients(K=5, n=600, d=12, seed=0, shift=0.0):
    rng = np.random.default_rng(seed)
    w = rng.normal(size=d)
    out = []
    for k in range(K):
        Xs, ys = {}, {}
        for p, m in (("train", n), ("validation", n // 3), ("test", n // 3)):
            X = rng.normal(size=(m, d)) + shift * k
            Xs[p] = X
            ys[p] = (rng.random(m) < 1 / (1 + np.exp(-(X @ w) * 0.5))).astype(float)
        out.append(Client(k, f"c{k}", Xs, ys))
    return out


def _pooled(clients, sc):
    Z = {p: sc.transform(np.vstack([c.X[p] for c in clients])) for p in ("train", "validation", "test")}
    y = {p: np.concatenate([c.y[p] for c in clients]) for p in ("train", "validation", "test")}
    return Z, y


def test_sample_weighted_mean_matches_platform_arithmetic():
    # (120*0.4 + 360*0.8)/480 = 0.7, the paper's worked example
    w = np.array([120.0, 360.0])
    u = np.array([[0.4], [0.8]])
    assert np.isclose((w[:, None] * u).sum(0) / w.sum(), 0.7)


def test_clip_preserves_direction_and_bounds_norm():
    d = np.array([3.0, 4.0])  # norm 5
    c, was = clip(d, 1.0)
    assert was and np.isclose(np.linalg.norm(c), 1.0) and np.allclose(c / np.linalg.norm(c), d / 5)
    c, was = clip(d, 10.0)
    assert not was and np.array_equal(c, d)


def test_full_batch_single_step_fedavg_equals_centralized_gradient_descent():
    """sum_k n_k/n (theta - eta grad F_k) = theta - eta grad J exactly, because
    sum_k n_k/n F_k = J. Checks the objective is consistent across tiers."""
    cl = _clients(K=4, n=300, shift=0.3)
    sc = federated_scaler(cl)
    Z, y = _pooled(cl, sc)
    lam = lam_for(1.0, len(y["train"]))
    th_star = fit_exact(Z["train"], y["train"], lam)
    J = objective(th_star, Z["train"], y["train"], lam)
    cfg = FedConfig(rounds=3, participation=1.0, local_epochs=1, batch_size=10**9, lr=0.5, clip_l2=1e9, seed=1)
    th_fed, _, _ = run_fedavg(cl, sc, cfg, Z_eval=Z, y_eval=y, theta_star=th_star, J_star=J)
    th = np.zeros(13)
    for _ in range(3):
        th = th - 0.5 * gradient(th, Z["train"], y["train"], lam)
    np.testing.assert_allclose(th_fed, th, atol=1e-12)


def test_fedavg_converges_to_the_centralized_optimum_on_iid_data():
    cl = _clients(K=5, n=800)
    sc = federated_scaler(cl)
    Z, y = _pooled(cl, sc)
    lam = lam_for(1.0, len(y["train"]))
    th_star = fit_exact(Z["train"], y["train"], lam)
    J = objective(th_star, Z["train"], y["train"], lam)
    cfg = FedConfig(rounds=60, local_epochs=1, lr=0.05, lr_decay=0.05, seed=2)
    th, log, _ = run_fedavg(cl, sc, cfg, Z_eval=Z, y_eval=y, theta_star=th_star, J_star=J)
    assert log[-1]["objective_gap"] < 1e-3
    assert log[-1]["objective_gap"] < log[0]["objective_gap"]


def test_stale_contract_updates_are_rejected_every_round():
    cl = _clients(K=3, n=200)
    sc = federated_scaler(cl)
    Z, y = _pooled(cl, sc)
    lam = lam_for(1.0, len(y["train"]))
    th_star = fit_exact(Z["train"], y["train"], lam)
    cfg = FedConfig(rounds=4, stale_contract_clients=[1], seed=0)
    _, log, _ = run_fedavg(cl, sc, cfg, Z_eval=Z, y_eval=y, theta_star=th_star, J_star=0.0)
    assert all(e["rejected_contract"] == 1 and e["accepted"] == 2 for e in log)


def test_round_with_too_few_valid_participants_does_not_activate():
    cl = _clients(K=2, n=200)
    sc = federated_scaler(cl)
    Z, y = _pooled(cl, sc)
    cfg = FedConfig(rounds=2, stale_contract_clients=[0], seed=0)
    th, log, _ = run_fedavg(cl, sc, cfg, Z_eval=Z, y_eval=y, theta_star=np.zeros(13), J_star=0.0)
    assert not any(e["activated"] for e in log) and np.all(th == 0)


def test_clipping_bounds_a_malicious_client():
    cl = _clients(K=5, n=400)
    sc = federated_scaler(cl)
    Z, y = _pooled(cl, sc)
    base = dict(rounds=1, local_epochs=1, seed=3)
    th_attack, log, _ = run_fedavg(cl, sc, FedConfig(**base, clip_l2=0.05, malicious={"client": 0, "scale": -1000}),
                                   Z_eval=Z, y_eval=y, theta_star=np.zeros(13), J_star=0.0)
    # every accepted delta has norm <= L, so the aggregate moves at most L from the start
    assert np.linalg.norm(th_attack) <= 0.05 + 1e-12
    assert log[0]["clipped"] >= 1


def test_federated_scaler_equals_pooled_scaler():
    cl = _clients(K=4, n=300, shift=1.0)
    a = federated_scaler(cl)
    b = Scaler.fit(np.vstack([c.X["train"] for c in cl]))
    np.testing.assert_allclose(a.mean, b.mean, atol=1e-12)
    np.testing.assert_allclose(a.std, b.std, rtol=1e-9)


def test_partitions_cover_rows_exactly_once():
    rng = np.random.default_rng(0)
    parts = partition_iid([100, 200, 300], 600, rng)
    assert np.array_equal(np.sort(np.concatenate(parts)), np.arange(600))
    groups = rng.integers(0, 6, 3000)
    parts = partition_dirichlet(groups, 5, 0.3, rng)
    assert np.array_equal(np.sort(np.concatenate(parts)), np.arange(3000))


def test_small_alpha_is_more_heterogeneous_than_large_alpha():
    rng = np.random.default_rng(1)
    groups = rng.integers(0, 6, 6000)

    def skew(alpha):
        parts = partition_dirichlet(groups, 5, alpha, np.random.default_rng(2))
        props = np.array([[np.mean(groups[p] == g) for g in range(6)] for p in parts])
        return np.abs(props - props.mean(0)).mean()
    assert skew(0.1) > skew(100.0)


def test_contract_comes_from_the_shared_spec():
    import json
    from pfiq import SPEC_PATH
    s = json.loads(SPEC_PATH.read_text())
    assert CONTRACT == {"feature_version": s["featureVersion"], "scaler_version": s["scalerVersion"],
                        "model_version": s["modelVersion"]}
