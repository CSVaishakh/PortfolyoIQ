"""Chronological train/validation/test splitting with purging and embargo.

A row belongs to the partition containing its DECISION date. Its label depends on
market data over the outcome window (d, end], so:

  purge    a row is dropped from partition P if its outcome window ends on or
           after the first session of the NEXT partition (its label would use
           data from that later period);
  embargo  a row is dropped from partition P if its decision date falls within
           the first `embargo` sessions of P (the market features of such rows
           use look-back windows dominated by the previous partition's sessions,
           whose outcomes it was trained on; this guards serial-correlation leakage).

Every removal is counted by reason.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

from .market import Market


@dataclass
class SplitConfig:
    train: tuple[str, str] = ("2011-01-01", "2019-12-31")
    validation: tuple[str, str] = ("2020-01-01", "2022-12-31")
    test: tuple[str, str] = ("2023-01-01", "2026-12-31")
    embargo: int = 10          # sessions
    purge: bool = True

    def to_dict(self):
        return asdict(self)


def chronological_split(df: pd.DataFrame, market: Market, cfg: SplitConfig) -> tuple[dict[str, np.ndarray], dict]:
    """Return ({'train','validation','test'} -> row positions, report)."""
    parts = ["train", "validation", "test"]
    bounds = {}
    for p in parts:
        a, b = getattr(cfg, p)
        lo = market.index_of(a)
        hi = int(market.dates.searchsorted(pd.Timestamp(b), side="right")) - 1
        bounds[p] = (lo, hi)
    for a, b in zip(parts, parts[1:]):
        if bounds[a][1] >= bounds[b][0]:
            raise ValueError(f"{a} and {b} overlap")

    d = df["d_idx"].to_numpy()
    end = df["end_idx"].to_numpy()
    out, report = {}, {"config": cfg.to_dict(), "bounds": {}, "partitions": {}}
    for k, p in enumerate(parts):
        lo, hi = bounds[p]
        inside = (d >= lo) & (d <= hi)
        keep = inside.copy()
        purged = np.zeros_like(inside)
        if cfg.purge and k + 1 < len(parts):
            nxt = bounds[parts[k + 1]][0]
            purged = inside & (end >= nxt)
        elif cfg.purge:
            purged = inside & (end > hi)   # outcome beyond the final period: unusable
        embargoed = np.zeros_like(inside)
        if k > 0 and cfg.embargo > 0:
            embargoed = inside & (d < lo + cfg.embargo)
        keep &= ~purged & ~embargoed
        out[p] = np.flatnonzero(keep)
        report["bounds"][p] = [str(market.dates[lo].date()), str(market.dates[hi].date())]
        report["partitions"][p] = {
            "in_period": int(inside.sum()),
            "purged_outcome_overlap": int((purged & inside).sum()),
            "embargoed": int((embargoed & ~purged).sum()),
            "kept": int(keep.sum()),
            "positive_rate": float(df["rebalancing_label"].to_numpy()[keep].mean()) if keep.any() else None,
            "first_decision": str(df["decision_date"].to_numpy()[keep].min()) if keep.any() else None,
            "last_decision": str(df["decision_date"].to_numpy()[keep].max()) if keep.any() else None,
            "last_label_end": str(df["label_end_date"].to_numpy()[keep].max()) if keep.any() else None,
        }
    outside = ~np.isin(np.arange(len(df)), np.concatenate([np.flatnonzero((d >= bounds[p][0]) & (d <= bounds[p][1])) for p in parts]))
    report["outside_all_periods"] = int(outside.sum())
    return out, report


def assert_no_leakage(df: pd.DataFrame, idx: dict[str, np.ndarray]) -> None:
    """Hard checks used by tests and every experiment run."""
    d, end = df["d_idx"].to_numpy(), df["end_idx"].to_numpy()
    order = ["train", "validation", "test"]
    for a, b in zip(order, order[1:]):
        if len(idx[a]) and len(idx[b]):
            assert end[idx[a]].max() < d[idx[b]].min(), f"{a} outcome window reaches into {b}"
    for a in order:
        for b in order:
            if a < b:
                assert not np.intersect1d(idx[a], idx[b]).size, f"{a}/{b} share rows"
