"""Dated portfolio-state generator (dataset v2).

Each generated row is ONE simulated rebalancing decision on a REAL NIFTY 50
session. For every row we record

  t0_idx/t0_date        last rebalance (portfolio set to its target weights)
  d_idx/decision_date   decision session; all 12 features use data <= d only
  end_idx/label_end_date  d + H; the forward outcome window is (d, d+H]

so that temporal splitting, purging and embargo can be applied exactly.

Two modes
---------
factor       Reconstruction of the paper's documented generator (Sec. III-B,
             Tables T3/T4, FACTS 8b). Holdings come from a fixed symbol list with
             persistent SHA-256 betas; span and forward asset returns are the
             REAL index return times beta plus N(0,(0.6 sigma)^2) sector and
             N(0,(1.1 sigma)^2) idiosyncratic shocks; forward returns add a
             regime-dependent reversion term. The original source is not in the
             repository, so the reversion-stress formula below is a documented
             reconstruction, not a copy.
constituent  Real adjusted closes of point-in-time NIFTY 50 members: drift over
             [t0, d] and forward returns over (d, d+H] are realised stock
             returns; ex-ante variance uses a shrunk 126-session trailing
             covariance known at d. No simulated shocks, no reversion term.

Label (paper E23): dCE = (t-w)'f + A [Var(w) - Var(t)] - c ||t-w||_1, y = 1{dCE>0}.
The three components are stored so (A, c) sensitivity needs no regeneration.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

from . import FEATURES
from .features import ce_components, ce_gain, portfolio_features
from .market import MIN_IDX, Market
from .universe import ConstituentUniverse, FactorUniverse

# Basket profiles (paper Table T3): holdings range, log-normal spread rho, single-sector flag
BASKETS = {
    "whole_universe":    ((30, 45), 0.05, False),
    "broad":             ((12, 25), 0.15, False),
    "mid":               ((8, 15), 0.30, False),
    "single_sector":     ((4, 8), 0.55, True),
    "focused":           ((4, 9), 1.20, False),
    "dominant_position": ((3, 7), 1.90, False),
}
DEFAULT_SHARES = {"whole_universe": 0.10, "broad": 0.22, "mid": 0.22,
                  "single_sector": 0.16, "focused": 0.18, "dominant_position": 0.12}


@dataclass
class GeneratorConfig:
    mode: str = "factor"                       # factor | constituent
    n_samples: int = 30_000
    seed: int = 20260804
    horizon: int = 21                          # FORWARD_TRADING_DAYS
    elapsed_range: tuple[int, int] = (5, 170)  # trading days since last rebalance
    calendar_ratio: float = 7.0 / 5.0          # trading -> calendar days for the feature
    basket_shares: dict = field(default_factory=lambda: dict(DEFAULT_SHARES))
    selection_tilt: float = 0.0                # >0 favours high-beta/high-vol names, <0 low
    risk_aversion: float = 45.0                # A
    cost: float = 0.0035                       # c, applied to ||t-w||_1
    # factor-mode constants (Table T4)
    sector_shock_scale: float = 0.6
    idio_shock_scale: float = 1.1
    reversion_sensitivity: float = 0.07
    reversion_clamp: tuple[float, float] = (-0.0945, 0.21)
    vol_pivot: float = 0.009
    vol_scale: float = 0.005
    dd_pivot: float = -0.05
    dd_scale: float = 0.08
    growth_floor: float = 0.01
    # constituent-mode constants
    cov_window: int = 126
    cov_shrink: float = 0.3
    date_range: tuple[str | None, str | None] = (None, None)  # optional decision-date window
    client: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _choose_basket(rng, shares: dict) -> str:
    names = list(shares)
    p = np.array([shares[k] for k in names], dtype=float)
    return names[rng.choice(len(names), p=p / p.sum())]


def _select(rng, avail: np.ndarray, sector_of: np.ndarray, n_range, single_sector: bool,
            score: np.ndarray | None, tilt: float) -> np.ndarray:
    """Pick holdings from `avail` (indices). `score` (z-scored beta or vol) with
    `tilt` biases selection; tilt=0 is uniform sampling without replacement."""
    lo, hi = n_range
    if single_sector:
        secs, counts = np.unique(sector_of[avail], return_counts=True)
        ok = secs[counts >= max(3, lo)]
        if len(ok):
            s = rng.choice(ok)
            avail = avail[sector_of[avail] == s]
    n = int(rng.integers(lo, hi + 1))
    n = max(1, min(n, len(avail)))
    if score is not None and tilt != 0.0:
        z = score[avail]
        z = (z - z.mean()) / (z.std() + 1e-12)
        p = np.exp(tilt * z)
        p /= p.sum()
        return rng.choice(avail, size=n, replace=False, p=p)
    return rng.choice(avail, size=n, replace=False)


def _targets(rng, n: int, rho: float) -> np.ndarray:
    t = np.exp(rho * rng.standard_normal(n))
    return t / t.sum()


def _valid_decision_range(cfg: GeneratorConfig, market: Market) -> tuple[int, int]:
    lo = max(MIN_IDX, cfg.elapsed_range[1])         # t0 = d - tau >= 0 for every tau
    hi = len(market) - 1 - cfg.horizon               # full forward window inside the series
    if cfg.date_range[0]:
        lo = max(lo, market.index_of(cfg.date_range[0]))
    if cfg.date_range[1]:
        hi = min(hi, market.index_of(pd.Timestamp(cfg.date_range[1])) - 1)
    if hi <= lo:
        raise ValueError("empty decision-date range")
    return lo, hi


def generate(cfg: GeneratorConfig, market: Market, universe=None) -> pd.DataFrame:
    rng = np.random.default_rng(cfg.seed)
    if cfg.mode == "factor":
        universe = universe or FactorUniverse.from_current_constituents()
    elif cfg.mode == "constituent":
        universe = universe or ConstituentUniverse.load(market)
    else:
        raise ValueError(cfg.mode)
    lo, hi = _valid_decision_range(cfg, market)
    H = cfg.horizon
    rows = []
    for k in range(cfg.n_samples):
        tau = int(rng.integers(cfg.elapsed_range[0], cfg.elapsed_range[1] + 1))
        d = int(rng.integers(lo, hi + 1))
        t0 = d - tau
        basket = _choose_basket(rng, cfg.basket_shares)
        n_range, rho, single = BASKETS[basket]

        if cfg.mode == "factor":
            avail = np.arange(len(universe.symbols))
            cols = _select(rng, avail, universe.sector_of, n_range, single, universe.beta, cfg.selection_tilt)
            tgt = _targets(rng, len(cols), rho)
            beta, sec = universe.beta[cols], universe.sector_of[cols]
            usec, sec_local = np.unique(sec, return_inverse=True)
            # span [t0, d]: real index move + simulated sector/idiosyncratic shocks
            c = market.close
            r_m = c[d] / c[t0] - 1.0
            lr = np.diff(np.log(c[t0:d + 1]))
            sig_span = (lr.std(ddof=0) if len(lr) > 1 else market.vol30[d]) * np.sqrt(tau)
            eta = rng.normal(0, cfg.sector_shock_scale * sig_span, len(usec))[sec_local]
            eps = rng.normal(0, cfg.idio_shock_scale * sig_span, len(cols))
            growth = np.maximum(cfg.growth_floor, 1.0 + beta * r_m + eta + eps)
            r_hold = growth - 1.0
            w = tgt * growth / np.dot(tgt, growth)
            # forward (d, d+H]: real index move + fresh shocks + regime-dependent reversion
            sig_h = market.vol30[d] * np.sqrt(H)
            r_fwd_m = c[d + H] / c[d] - 1.0
            eta_f = rng.normal(0, cfg.sector_shock_scale * sig_h, len(usec))[sec_local]
            eps_f = rng.normal(0, cfg.idio_shock_scale * sig_h, len(cols))
            stress = (1.0 + 0.5 * (market.vol30[d] - cfg.vol_pivot) / cfg.vol_scale
                      + 0.5 * (cfg.dd_pivot - market.dd90[d]) / cfg.dd_scale - 0.5 * market.trend[d])
            kappa = float(np.clip(cfg.reversion_sensitivity * stress, *cfg.reversion_clamp))
            rp = float(np.dot(w, r_hold))
            f = beta * r_fwd_m + eta_f + eps_f - kappa * (r_hold - rp)

            def var_ex(x):
                secw = np.bincount(sec_local, weights=x)
                return sig_h ** 2 * (np.dot(x, beta) ** 2 + cfg.sector_shock_scale ** 2 * np.dot(secw, secw)
                                     + cfg.idio_shock_scale ** 2 * np.dot(x, x))
            var_w, var_t = var_ex(w), var_ex(tgt)
        else:
            avail = universe.eligible(t0)
            score = None
            if cfg.selection_tilt != 0.0:
                score = np.zeros(len(universe.symbols))
                score[avail] = universe.trailing_vol(avail, t0, cfg.cov_window)
            cols = _select(rng, avail, universe.sector_of, n_range, single, score, cfg.selection_tilt)
            tgt = _targets(rng, len(cols), rho)
            sec = universe.sector_of[cols]
            path = universe.price_path(cols, t0, d + H)
            p0, pd_, ph = path[0], path[tau], path[tau + H]
            growth = pd_ / p0
            r_hold = growth - 1.0
            w = tgt * growth / np.dot(tgt, growth)
            f = ph / pd_ - 1.0
            kappa = np.nan
            cov = universe.trailing_cov(cols, d, cfg.cov_window, cfg.cov_shrink) * H
            var_w, var_t = float(w @ cov @ w), float(tgt @ cov @ tgt)

        pf = portfolio_features(w, r_hold, sec)
        days = float(round(tau * cfg.calendar_ratio))
        x = np.concatenate([pf, [days], market.features(d)])
        g_ret, g_var, l1 = ce_components(tgt, w, f, var_w, var_t)
        dce = ce_gain(g_ret, g_var, l1, cfg.risk_aversion, cfg.cost)
        rows.append((k, cfg.client, basket, t0, d, d + H, tau, *x, g_ret, g_var, l1, kappa, dce, int(dce > 0)))

    cols_out = (["sample_id", "client", "basket", "t0_idx", "d_idx", "end_idx", "elapsed_trading"]
                + FEATURES + ["ce_return_gain", "ce_variance_gain", "turnover_l1", "reversion_kappa",
                              "ce_gain", "rebalancing_label"])
    df = pd.DataFrame(rows, columns=cols_out)
    df.insert(4, "t0_date", market.dates[df["t0_idx"]].strftime("%Y-%m-%d"))
    df.insert(6, "decision_date", market.dates[df["d_idx"]].strftime("%Y-%m-%d"))
    df.insert(8, "label_end_date", market.dates[df["end_idx"]].strftime("%Y-%m-%d"))
    df["mode"] = cfg.mode
    return df


def relabel(df: pd.DataFrame, risk_aversion: float, cost: float) -> np.ndarray:
    """Labels for a different (A, c) from the stored CE components."""
    return (ce_gain(df["ce_return_gain"], df["ce_variance_gain"], df["turnover_l1"], risk_aversion, cost) > 0).astype(int).to_numpy()
