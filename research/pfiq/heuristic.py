"""Legacy heuristic label (featureEngineering.ts computeLabelScore), used only as
the rule-oracle negative control, plus the paper's deterministic rule baselines.
Verbatim port of paper/scripts/reproduce.py::heuristic_label, vectorised."""

from __future__ import annotations

import numpy as np

from . import FEATURES

_I = {f: i for i, f in enumerate(FEATURES)}


def heuristic_label(X: np.ndarray) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    g = lambda f: X[:, _I[f]]
    days, drift, wmax, sect = g("days_since_last_rebalance"), g("total_weight_drift"), g("max_stock_weight"), g("sector_concentration")
    dd, tr, mvol, pvol, top3 = g("market_drawdown_90d"), g("market_trend"), g("market_volatility_30d"), g("portfolio_volatility"), g("top3_concentration")
    t = 2.5 * (2.0 / (1.0 + np.exp(-(days - 60.0) / 40.0)) - 1.0)
    d = np.zeros(len(X))
    d += np.select([drift > 0.80, drift > 0.50, drift < 0.20], [1.2, 0.6, -0.8], 0.0)
    d += np.select([wmax > 0.55, wmax > 0.40, wmax < 0.15], [0.8, 0.3, -0.5], 0.0)
    d += np.select([sect > 0.75, sect > 0.55, sect < 0.25], [0.8, 0.3, -0.4], 0.0)
    d += np.select([dd < -0.20, dd < -0.10, dd > 0.05], [0.6, 0.3, -0.4], 0.0)
    d += np.where(tr == 0, -0.4, 0.0)
    d += np.select([mvol > 0.025, mvol < 0.008], [0.5, -0.3], 0.0)
    d += np.select([pvol > 0.025, pvol < 0.005], [0.4, -0.2], 0.0)
    d += np.where(top3 > 0.85, 0.4, 0.0)
    score = np.clip(t, -2.5, 2.5) + np.clip(d, -2.5, 2.5)
    return (1.0 / (1.0 + np.exp(-score)) >= 0.5).astype(int)


def rule_calendar(X: np.ndarray, days: float = 90) -> np.ndarray:
    """B1: rebalance when days since last rebalance >= 90 (calendar-day feature)."""
    return (X[:, _I["days_since_last_rebalance"]] >= days).astype(int)


def rule_band(X: np.ndarray, drift: float = 0.20, wmax: float = 0.35) -> np.ndarray:
    """B2: total weight drift > 0.20 AND max stock weight > 0.35 (paper definition)."""
    return ((X[:, _I["total_weight_drift"]] > drift) & (X[:, _I["max_stock_weight"]] > wmax)).astype(int)
