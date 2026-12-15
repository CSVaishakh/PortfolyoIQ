"""Classification metrics (identical definitions to paper/scripts/reproduce.py)."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score,
                             brier_score_loss, f1_score, matthews_corrcoef, precision_score,
                             recall_score, roc_auc_score)


def ece(y_true, p, bins: int = 10) -> float:
    """Expected calibration error, 10 equal-width bins (as reproduce.py)."""
    y_true, p = np.asarray(y_true), np.asarray(p)
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for b in range(bins):
        lo, hi = edges[b], edges[b + 1]
        m = (p > lo) & (p <= hi) if b > 0 else (p >= lo) & (p <= hi)
        if m.any():
            total += m.mean() * abs(p[m].mean() - y_true[m].mean())
    return float(total)


def classification_metrics(y_true, p, threshold: float = 0.5) -> dict:
    y_true, p = np.asarray(y_true).astype(int), np.asarray(p, dtype=float)
    pred = (p >= threshold).astype(int)
    both = len(np.unique(y_true)) == 2
    return {
        "n": int(len(y_true)),
        "positive_rate": float(y_true.mean()),
        "auc": float(roc_auc_score(y_true, p)) if both else float("nan"),
        "pr_auc": float(average_precision_score(y_true, p)) if both else float("nan"),
        "accuracy": float(accuracy_score(y_true, pred)),
        "precision": float(precision_score(y_true, pred, zero_division=0)),
        "recall": float(recall_score(y_true, pred, zero_division=0)),
        "f1": float(f1_score(y_true, pred, zero_division=0)),
        "mcc": float(matthews_corrcoef(y_true, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, pred)) if both else float("nan"),
        "brier": float(brier_score_loss(y_true, p)),
        "ece": ece(y_true, p),
    }


def block_bootstrap_auc(y, p, groups, n_boot: int = 1000, seed: int = 0) -> dict:
    """AUC CI resampling whole groups (decision dates) rather than rows: portfolio
    states that share a market date are not independent observations."""
    rng = np.random.default_rng(seed)
    y, p, groups = map(np.asarray, (y, p, groups))
    uniq, inv = np.unique(groups, return_inverse=True)
    members = [np.flatnonzero(inv == g) for g in range(len(uniq))]
    vals = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(uniq), len(uniq))
        idx = np.concatenate([members[g] for g in pick])
        if len(np.unique(y[idx])) == 2:
            vals.append(roc_auc_score(y[idx], p[idx]))
    vals = np.array(vals)
    return {"n_groups": int(len(uniq)), "n_boot": int(len(vals)), "auc_mean": float(vals.mean()),
            "auc_ci95": [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]}
