"""Portfolio execution simulator and strategies (Phase 4).

Conventions (identical for every strategy)
------------------------------------------
* Prices: daily adjusted closes of point-in-time NIFTY 50 members, aligned to the
  NIFTY calendar. A holding that stops trading is carried at its last price
  (cash-equivalent), never removed with hindsight.
* Holdings are chosen at the start from members eligible on that day and are NOT
  reconstituted when index membership changes (an investor's book, not an index fund).
* Fractional shares, fully invested, no cash buffer, no taxes.
* Signal timing: a signal is computed from information up to the close of session x
  and EXECUTED at the close of session x+1 (one-session lag; no look-ahead).
* Rebalancing restores the target weights exactly. Cost = c * (traded value),
  where traded value = sum_i |trade_i| (buys + sells), i.e. the same c*||t-w||_1
  convention as the label (paper E23). The post-trade value V' solves
      V' = V - c * sum_i |t_i V' - v_i|          (solved by fixed-point iteration).
* The initial purchase is identical for all strategies and is not charged.

Strategies
----------
A buy_and_hold   never rebalance
B calendar       rebalance every `period` (90) trading sessions
C drift_band     total_weight_drift > 0.20 AND max_stock_weight > 0.35
                 (the paper's band rule, on the contract's feature definitions; because
                 total_weight_drift measures drift from EQUAL weight, the rule stays true
                 after rebalancing whenever targets are unequal and fires almost daily)
C' target_band   sum_i |w_i - t_i| > 0.20 (conventional target-relative band; added
                 as a well-posed comparator, not part of the paper's original set)
D ml             12-feature vector -> logistic model; rebalance when p >= threshold
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .features import portfolio_features
from .market import Market

TRADING_DAYS = 252


@dataclass
class PortfolioSpec:
    pid: int
    basket: str
    cols: np.ndarray        # column indices into the universe price matrix
    targets: np.ndarray
    sectors: np.ndarray


@dataclass
class Strategy:
    name: str
    kind: str                       # buy_and_hold | calendar | drift_band | ml
    period: int = 90
    drift: float = 0.20
    wmax: float = 0.35
    theta: np.ndarray | None = None  # [w..., b] in standardized space
    scaler_mean: np.ndarray | None = None
    scaler_std: np.ndarray | None = None
    threshold: float = 0.5
    calendar_ratio: float = 7.0 / 5.0


@dataclass
class BacktestResult:
    values: np.ndarray           # daily portfolio value, sessions start..end
    rebalance_idx: list[int]
    turnover_two_sided: float    # sum over rebalances of traded value / pre-trade value
    costs: float                 # currency units
    probs: list = field(default_factory=list)


def rebalance_value(v: np.ndarray, t: np.ndarray, c: float, iters: int = 50) -> tuple[float, float]:
    """Post-trade portfolio value V' and traded value for target weights t."""
    V = v.sum()
    Vp = V
    for _ in range(iters):
        traded = np.abs(t * Vp - v).sum()
        new = V - c * traded
        if abs(new - Vp) < 1e-12 * V:
            Vp = new
            break
        Vp = new
    return Vp, np.abs(t * Vp - v).sum()


def _signal(strategy: Strategy, w, r, sectors, since, mkt_feat, targets=None) -> tuple[bool, float | None]:
    if strategy.kind == "buy_and_hold":
        return False, None
    if strategy.kind == "target_band":
        return bool(np.abs(w - targets).sum() > strategy.drift), None
    if strategy.kind == "calendar":
        return since >= strategy.period, None
    pf = portfolio_features(w, r, sectors)
    if strategy.kind == "drift_band":
        return bool(pf[3] > strategy.drift and pf[1] > strategy.wmax), None
    if strategy.kind == "ml":
        x = np.concatenate([pf, [float(round(since * strategy.calendar_ratio))], mkt_feat])
        z = np.where(strategy.scaler_std < 1e-9, 0.0, (x - strategy.scaler_mean) / np.where(strategy.scaler_std < 1e-9, 1, strategy.scaler_std))
        p = 1.0 / (1.0 + np.exp(-(z @ strategy.theta[:-1] + strategy.theta[-1])))
        return bool(p >= strategy.threshold), float(p)
    raise ValueError(strategy.kind)


def run_backtest(prices: np.ndarray, market: Market, spec: PortfolioSpec, strategy: Strategy,
                 start: int, end: int, cost: float, v0: float = 1.0, record_probs: bool = False) -> BacktestResult:
    """prices: (T, n_holdings) path for spec.cols, already forward-filled, covering
    sessions start..end (row 0 = start)."""
    P = prices
    n_days = end - start + 1
    shares = spec.targets * v0 / P[0]
    basis = P[0].copy()
    since = 0
    pending = False
    values = np.empty(n_days)
    reb, turnover, costs, probs = [], 0.0, 0.0, []
    for k in range(n_days):
        px = P[k]
        v = shares * px
        if pending:                                   # execute yesterday's signal at today's close
            V = v.sum()
            Vp, traded = rebalance_value(v, spec.targets, cost)
            costs += V - Vp
            turnover += traded / V
            shares = spec.targets * Vp / px
            basis = px.copy()
            since = 0
            reb.append(start + k)
            v = shares * px
            pending = False
        V = v.sum()
        values[k] = V
        if k == n_days - 1:
            break
        w = v / V
        sig, p = _signal(strategy, w, px / basis - 1.0, spec.sectors, since, market.features(start + k), spec.targets)
        if record_probs and p is not None:
            probs.append(p)
        pending = sig
        since += 1
    return BacktestResult(values, reb, turnover, costs, probs)


# ───────────────────────────── financial metrics ─────────────────────────────
def financial_metrics(values: np.ndarray, rf_annual: float = 0.0) -> dict:
    """Daily simple returns; annualisation with 252 sessions; Sharpe/Sortino on
    daily excess returns over a constant risk-free rate; drawdown from the running
    peak of the equity curve (close-to-close)."""
    r = values[1:] / values[:-1] - 1.0
    n = len(r)
    rf_d = (1.0 + rf_annual) ** (1.0 / TRADING_DAYS) - 1.0
    ex = r - rf_d
    years = n / TRADING_DAYS
    cagr = (values[-1] / values[0]) ** (1.0 / years) - 1.0
    vol = r.std(ddof=1) * np.sqrt(TRADING_DAYS)
    downside = np.sqrt(np.mean(np.minimum(ex, 0.0) ** 2)) * np.sqrt(TRADING_DAYS)
    peak = np.maximum.accumulate(values)
    dd = values / peak - 1.0
    mdd = float(dd.min())
    return {
        "annualized_return": float(r.mean() * TRADING_DAYS),
        "cagr": float(cagr),
        "annualized_volatility": float(vol),
        "sharpe": float(ex.mean() / r.std(ddof=1) * np.sqrt(TRADING_DAYS)) if r.std() > 0 else float("nan"),
        "sortino": float(ex.mean() * TRADING_DAYS / downside) if downside > 0 else float("nan"),
        "max_drawdown": mdd,
        "calmar": float(cagr / abs(mdd)) if mdd < 0 else float("nan"),
        "final_value": float(values[-1]),
    }


def ce_utility(values: np.ndarray, risk_aversion: float, horizon: int = 21) -> float:
    """Realised certainty equivalent in the label's units: horizon-scaled mean
    daily return minus A * horizon-scaled variance (paper E23 objective)."""
    r = values[1:] / values[:-1] - 1.0
    return float(horizon * r.mean() - risk_aversion * horizon * r.var(ddof=1))


# ───────────────────────────── portfolio sampling ─────────────────────────────
def sample_portfolios(universe, start: int, n: int, seed: int, basket_shares: dict, baskets: dict) -> list[PortfolioSpec]:
    """Portfolios formed on session `start` from point-in-time members with a
    valid price that day (information available at `start`)."""
    from .generator import _choose_basket, _select, _targets
    rng = np.random.default_rng(seed)
    avail = universe.eligible(start)
    out = []
    for pid in range(n):
        basket = _choose_basket(rng, basket_shares)
        n_range, rho, single = baskets[basket]
        cols = _select(rng, avail, universe.sector_of, n_range, single, None, 0.0)
        out.append(PortfolioSpec(pid, basket, cols, _targets(rng, len(cols), rho), universe.sector_of[cols]))
    return out


def price_block(universe, spec: PortfolioSpec, start: int, end: int) -> np.ndarray:
    return universe.price_path(spec.cols, start, end)


def block_bootstrap_mean_diff(x: np.ndarray, block: int = 21, n_boot: int = 2000, seed: int = 0) -> dict:
    """Circular block bootstrap CI for the mean of a daily series (serially
    dependent; blocks of `block` sessions)."""
    rng = np.random.default_rng(seed)
    n = len(x)
    nb = int(np.ceil(n / block))
    means = np.empty(n_boot)
    for b in range(n_boot):
        starts = rng.integers(0, n, nb)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        means[b] = x[idx].mean()
    return {"mean": float(x.mean()), "ci95": [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))],
            "p_two_sided": float(2 * min((means <= 0).mean(), (means >= 0).mean()))}
