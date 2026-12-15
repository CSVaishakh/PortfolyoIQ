"""Logistic regression with ONE explicit objective shared by centralized, local
and federated training.

  J(theta) = (1/n) sum_i logloss(y_i, sigma(x_i'w + b)) + (lam/2) ||w||^2

(intercept b is not penalised). With lam = 1/(C n), argmin J equals
sklearn LogisticRegression(C=C, penalty='l2') — verified in tests. For a
federation with client objectives F_k (same lam, local mean loss),
sum_k (n_k/n) F_k = J, so FedAvg targets exactly the centralized optimum.

theta is stored as a flat vector [w_1..w_d, b] (d+1,), matching the platform's
(coeff[1xd], intercept[1]) contract.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, log_expit


@dataclass(frozen=True)
class Scaler:
    mean: np.ndarray
    std: np.ndarray

    @classmethod
    def fit(cls, X: np.ndarray) -> "Scaler":
        return cls(X.mean(axis=0), X.std(axis=0, ddof=0))

    @classmethod
    def from_moments(cls, n: int, s1: np.ndarray, s2: np.ndarray) -> "Scaler":
        """Exact pooled scaler from aggregated sufficient statistics
        (count, sum, sum of squares) — used for federated scaler fitting."""
        mu = s1 / n
        var = np.maximum(s2 / n - mu ** 2, 0.0)
        return cls(mu, np.sqrt(var))

    def transform(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=float)
        return np.where(self.std < 1e-9, 0.0, (X - self.mean) / np.where(self.std < 1e-9, 1.0, self.std))


def logits(theta: np.ndarray, Z: np.ndarray) -> np.ndarray:
    return Z @ theta[:-1] + theta[-1]


def predict_proba(theta: np.ndarray, Z: np.ndarray) -> np.ndarray:
    return expit(logits(theta, Z))


def objective(theta: np.ndarray, Z: np.ndarray, y: np.ndarray, lam: float) -> float:
    s = logits(theta, Z)
    # logloss = -[y log sig(s) + (1-y) log sig(-s)]
    loss = -(y * log_expit(s) + (1 - y) * log_expit(-s)).mean()
    return float(loss + 0.5 * lam * np.dot(theta[:-1], theta[:-1]))


def gradient(theta: np.ndarray, Z: np.ndarray, y: np.ndarray, lam: float) -> np.ndarray:
    r = expit(logits(theta, Z)) - y
    g = np.empty_like(theta)
    g[:-1] = Z.T @ r / len(y) + lam * theta[:-1]
    g[-1] = r.mean()
    return g


def fit_exact(Z: np.ndarray, y: np.ndarray, lam: float, theta0: np.ndarray | None = None,
              tol: float = 1e-10) -> np.ndarray:
    """Full-batch L-BFGS to the optimum of J (the centralized reference)."""
    th = np.zeros(Z.shape[1] + 1) if theta0 is None else theta0.copy()
    res = minimize(objective, th, args=(Z, y, lam), jac=gradient, method="L-BFGS-B",
                   options={"maxiter": 5000, "gtol": tol, "ftol": 1e-15})
    return res.x


def sgd_local(theta: np.ndarray, Z: np.ndarray, y: np.ndarray, lam: float, *, epochs: int,
              batch_size: int, lr: float, rng: np.random.Generator) -> tuple[np.ndarray, int]:
    """Warm-started minibatch SGD on the client objective F_k (same lam).
    Returns (theta, number of gradient steps)."""
    th = theta.copy()
    n = len(y)
    steps = 0
    for _ in range(epochs):
        perm = rng.permutation(n)
        for s in range(0, n, batch_size):
            b = perm[s:s + batch_size]
            th -= lr * gradient(th, Z[b], y[b], lam)
            steps += 1
    return th, steps


def lam_for(C: float, n: int) -> float:
    return 1.0 / (C * n)
