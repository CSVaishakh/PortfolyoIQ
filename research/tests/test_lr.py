"""The shared logistic-regression objective."""

import numpy as np
from sklearn.linear_model import LogisticRegression

from pfiq.lr import Scaler, fit_exact, gradient, lam_for, objective, sgd_local


def _data(n=3000, d=12, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, d)) * rng.uniform(0.5, 3, d) + rng.normal(size=d)
    w = rng.normal(size=d)
    y = (rng.random(n) < 1 / (1 + np.exp(-(X @ w * 0.3 + 0.2)))).astype(float)
    return X, y


def test_exact_optimum_equals_sklearn():
    X, y = _data()
    Z = Scaler.fit(X).transform(X)
    th = fit_exact(Z, y, lam_for(1.0, len(y)))
    sk = LogisticRegression(C=1.0, max_iter=10000, tol=1e-12).fit(Z, y)
    np.testing.assert_allclose(th[:-1], sk.coef_[0], atol=1e-5)
    np.testing.assert_allclose(th[-1], sk.intercept_[0], atol=1e-5)


def test_gradient_matches_finite_differences():
    X, y = _data(500)
    Z = Scaler.fit(X).transform(X)
    th = np.random.default_rng(1).normal(size=13) * 0.3
    lam = 0.01
    g = gradient(th, Z, y, lam)
    eps = 1e-6
    num = np.array([(objective(th + eps * e, Z, y, lam) - objective(th - eps * e, Z, y, lam)) / (2 * eps)
                    for e in np.eye(13)])
    np.testing.assert_allclose(g, num, atol=1e-7)


def test_sgd_approaches_the_exact_optimum():
    X, y = _data()
    Z = Scaler.fit(X).transform(X)
    lam = lam_for(1.0, len(y))
    th_star = fit_exact(Z, y, lam)
    th, _ = sgd_local(np.zeros(13), Z, y, lam, epochs=40, batch_size=64, lr=0.05, rng=np.random.default_rng(0))
    assert objective(th, Z, y, lam) - objective(th_star, Z, y, lam) < 1e-3


def test_scaler_from_moments_equals_pooled_fit():
    X, _ = _data(2000)
    parts = np.array_split(X, 5)
    s1 = sum(p.sum(0) for p in parts)
    s2 = sum((p ** 2).sum(0) for p in parts)
    a, b = Scaler.from_moments(len(X), s1, s2), Scaler.fit(X)
    np.testing.assert_allclose(a.mean, b.mean, atol=1e-12)
    np.testing.assert_allclose(a.std, b.std, rtol=1e-9)


def test_zero_variance_feature_maps_to_zero():
    X = np.ones((10, 3))
    X[:, 1] = np.arange(10)
    Z = Scaler.fit(X).transform(X)
    assert np.all(Z[:, 0] == 0) and np.all(np.isfinite(Z))
