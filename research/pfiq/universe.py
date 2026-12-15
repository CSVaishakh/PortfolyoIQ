"""Security universes for the generator and the backtester.

FactorUniverse      — the paper's original construction: a fixed list of index
                      symbols with sectors and persistent SHA-256-derived betas
                      in [0.55, 1.55]; asset returns are simulated from the real
                      index path plus sector and idiosyncratic shocks.
ConstituentUniverse — real adjusted closes for every NIFTY 50 member since
                      2011, with point-in-time membership (no current-constituent
                      substitution) aligned to the market calendar.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import RESEARCH
from .market import Market

PIT_PATH = RESEARCH / "data" / "reference" / "nifty50_pit.json"
PRICES_PATH = RESEARCH / "data" / "derived" / "constituent_adjclose.csv.gz"
COVERAGE_PATH = RESEARCH / "data" / "derived" / "constituent_coverage.json"


def sha_beta(symbol: str, lo: float = 0.55, hi: float = 1.55) -> float:
    u = int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return lo + (hi - lo) * u


def load_pit() -> dict:
    return json.loads(PIT_PATH.read_text(encoding="utf-8"))


@dataclass
class FactorUniverse:
    symbols: list[str]
    sector_of: np.ndarray       # int sector id per symbol
    beta: np.ndarray
    sector_names: list[str]

    @classmethod
    def from_current_constituents(cls, beta_range=(0.55, 1.55)) -> "FactorUniverse":
        pit = load_pit()
        syms = pit["periods"][-1]["members"]
        names = sorted({pit["sectors"][s] for s in syms})
        sec = np.array([names.index(pit["sectors"][s]) for s in syms])
        beta = np.array([sha_beta(s, *beta_range) for s in syms])
        return cls(syms, sec, beta, names)


@dataclass
class ConstituentUniverse:
    market: Market
    symbols: list[str]
    prices: np.ndarray                 # (T, N) adjusted close aligned to market dates; NaN = not trading
    sector_of: np.ndarray
    sector_names: list[str]
    member_mask: np.ndarray            # (T, N) bool point-in-time membership
    coverage: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, market: Market, max_ffill: int = 5) -> "ConstituentUniverse":
        pit = load_pit()
        px = pd.read_csv(PRICES_PATH, index_col=0, parse_dates=True)
        syms = [s for s in pit["symbols"] if s in px.columns]
        px = px[syms]
        # align to the market calendar; bridge short holiday mismatches only
        aligned = px.reindex(px.index.union(market.dates)).sort_index().ffill(limit=max_ffill)
        aligned = aligned.reindex(market.dates)
        prices = aligned.to_numpy(dtype=float)
        names = sorted({pit["sectors"][s] for s in syms})
        sec = np.array([names.index(pit["sectors"][s]) for s in syms])
        mask = np.zeros(prices.shape, dtype=bool)
        froms = [pd.Timestamp(p["from"]) for p in pit["periods"]]
        for k, p in enumerate(pit["periods"]):
            lo = market.dates.searchsorted(froms[k])
            hi = market.dates.searchsorted(froms[k + 1]) if k + 1 < len(froms) else len(market.dates)
            cols = [syms.index(s) for s in p["members"] if s in syms]
            mask[lo:hi, cols] = True
        cov = json.loads(COVERAGE_PATH.read_text()) if COVERAGE_PATH.exists() else []
        return cls(market, syms, prices, sec, names, mask, cov)

    def eligible(self, i: int) -> np.ndarray:
        """Point-in-time members with a valid price on session i (information known at i)."""
        return np.flatnonzero(self.member_mask[i] & np.isfinite(self.prices[i]))

    def price_path(self, cols: np.ndarray, i0: int, i1: int) -> np.ndarray:
        """Prices for `cols` over sessions i0..i1 inclusive. A holding that stops
        trading (delisting/suspension) is carried at its last price, i.e. treated
        as cash-equivalent from then on — never dropped with hindsight."""
        p = pd.DataFrame(self.prices[i0:i1 + 1][:, cols]).ffill().to_numpy()
        return p

    def trailing_cov(self, cols: np.ndarray, i: int, window: int = 126, shrink: float = 0.3) -> np.ndarray:
        """Daily log-return covariance over sessions (i-window, i], shrunk toward
        its diagonal. Uses information available at the close of session i."""
        p = pd.DataFrame(self.prices[max(0, i - window):i + 1][:, cols]).ffill()
        lr = np.log(p).diff().iloc[1:].fillna(0.0).to_numpy()
        if lr.shape[0] < 20:
            return np.diag(np.full(len(cols), 0.02 ** 2))
        s = np.cov(lr, rowvar=False, ddof=1)
        s = np.atleast_2d(s)
        return (1 - shrink) * s + shrink * np.diag(np.diag(s))

    def trailing_vol(self, cols: np.ndarray, i: int, window: int = 126) -> np.ndarray:
        p = pd.DataFrame(self.prices[max(0, i - window):i + 1][:, cols]).ffill()
        lr = np.log(p).diff().iloc[1:]
        v = lr.std(ddof=1).to_numpy()
        return np.where(np.isfinite(v), v, np.nanmedian(v) if np.isfinite(v).any() else 0.02)
