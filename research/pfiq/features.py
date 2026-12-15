"""Portfolio features — a port of computePortfolioFeatures in
apps/react-client/lib/featureEngineering.ts, plus the CE-gain label (paper E23).

Inputs are per-holding arrays at the decision date:
  w : current weights (sum to 1)
  r : holding return since purchase/last rebalance, (P_now / P_basis - 1)
  sector : integer sector id per holding
"""

from __future__ import annotations

import numpy as np


def portfolio_features(w: np.ndarray, r: np.ndarray, sector: np.ndarray) -> np.ndarray:
    n = len(w)
    rp = float(np.dot(w, r))
    srt = np.sort(w)[::-1]
    sec = np.bincount(sector, weights=w)
    return np.array([
        float(n),
        float(srt[0]),
        float(srt[:min(3, n)].sum()),
        float(np.abs(w - 1.0 / n).sum()),          # drift vs EQUAL weight (contract v1 definition)
        rp,
        float(np.dot(w, (r - rp) ** 2)),            # cross-sectional dispersion since purchase
        float(sec.max()),
    ])


def ce_components(t: np.ndarray, w: np.ndarray, f: np.ndarray, var_w: float, var_t: float) -> tuple[float, float, float]:
    """Return (return_gain, variance_gain, l1_turnover) so that
    dCE(A, c) = return_gain + A * variance_gain - c * l1_turnover   (paper E23)."""
    d = t - w
    return float(np.dot(d, f)), float(var_w - var_t), float(np.abs(d).sum())


def ce_gain(ret_gain, var_gain, l1, risk_aversion: float, cost: float):
    return ret_gain + risk_aversion * var_gain - cost * l1
