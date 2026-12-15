"""Temporal integrity: dating, look-ahead invariance, purging and embargo."""

import dataclasses

import numpy as np
import pandas as pd
import pytest

from pfiq import FEATURES
from pfiq.generator import GeneratorConfig, generate, relabel
from pfiq.market import Market, market_features
from pfiq.splits import SplitConfig, assert_no_leakage, chronological_split


@pytest.fixture(scope="module")
def small(market):
    return generate(GeneratorConfig(n_samples=4000, seed=7), market)


def test_every_row_is_dated_on_a_real_session(small, market):
    sessions = set(market.dates.strftime("%Y-%m-%d"))
    for col in ("t0_date", "decision_date", "label_end_date"):
        assert small[col].isin(sessions).all()
    assert (small["t0_idx"] < small["d_idx"]).all()
    assert (small["end_idx"] - small["d_idx"] == 21).all()
    assert (small["d_idx"] - small["t0_idx"] == small["elapsed_trading"]).all()
    assert small["sample_id"].is_unique


def test_market_features_ignore_future_closes(market):
    k = 2000
    c2 = market.close.copy()
    c2[k + 1:] *= np.exp(np.random.default_rng(0).normal(0, 0.05, len(c2) - k - 1))
    f2 = market_features(c2)
    for a, b in zip((market.ret30, market.vol30, market.dd90, market.trend), f2):
        np.testing.assert_array_equal(a[:k + 1], b[:k + 1])


def _perturbed(market, k):
    c2 = market.close.copy()
    c2[k:] *= np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.02, len(c2) - k)))
    return Market(market.dates, c2, *market_features(c2))


def test_features_use_only_information_up_to_decision_date(small, market):
    """Perturb every close from session k on. Rows decided before k must keep all
    12 features; rows whose outcome window ends before k must also keep labels."""
    k = 2500
    alt = generate(GeneratorConfig(n_samples=4000, seed=7), _perturbed(market, k))
    pre = (small["d_idx"] < k).to_numpy()
    np.testing.assert_allclose(small.loc[pre, FEATURES].to_numpy(), alt.loc[pre, FEATURES].to_numpy(), atol=1e-12)
    done = (small["end_idx"] < k).to_numpy()
    np.testing.assert_array_equal(small.loc[done, "rebalancing_label"], alt.loc[done, "rebalancing_label"])
    # and the perturbation does reach labels whose window straddles k (the test has power)
    straddle = pre & ~done
    assert straddle.sum() > 0
    assert (small.loc[straddle, "ce_gain"].to_numpy() != alt.loc[straddle, "ce_gain"].to_numpy()).any()


def test_split_purges_overlapping_outcome_windows(small, market):
    idx, rep = chronological_split(small, market, SplitConfig(embargo=10))
    assert_no_leakage(small, idx)
    val_start = market.index_of("2020-01-01")
    test_start = market.index_of("2023-01-01")
    assert small["end_idx"].to_numpy()[idx["train"]].max() < val_start
    assert small["end_idx"].to_numpy()[idx["validation"]].max() < test_start
    assert small["d_idx"].to_numpy()[idx["validation"]].min() >= val_start + 10
    assert small["d_idx"].to_numpy()[idx["test"]].min() >= test_start + 10
    # removal is accounted for row by row
    for p, r in rep["partitions"].items():
        assert r["kept"] == r["in_period"] - r["purged_outcome_overlap"] - r["embargoed"]
        assert r["kept"] == len(idx[p])
    # purge actually removed something (windows do straddle boundaries)
    assert rep["partitions"]["train"]["purged_outcome_overlap"] > 0


def test_split_without_purge_would_leak(small, market):
    idx, _ = chronological_split(small, market, SplitConfig(embargo=0, purge=False))
    with pytest.raises(AssertionError):
        assert_no_leakage(small, idx)


def test_overlapping_periods_are_rejected(small, market):
    with pytest.raises(ValueError):
        chronological_split(small, market, SplitConfig(validation=("2019-06-01", "2022-12-31")))


def test_relabel_matches_generation(small):
    np.testing.assert_array_equal(relabel(small, 45.0, 0.0035), small["rebalancing_label"])
    # more costly trading can only remove positives
    assert relabel(small, 45.0, 0.0100).sum() <= small["rebalancing_label"].sum()


def test_days_feature_has_no_label_term(small):
    """days_since_last_rebalance is a deterministic function of elapsed time only."""
    np.testing.assert_array_equal(small["days_since_last_rebalance"], np.round(small["elapsed_trading"] * 7 / 5))


def test_generator_is_deterministic(market):
    a = generate(GeneratorConfig(n_samples=500, seed=11), market)
    b = generate(GeneratorConfig(n_samples=500, seed=11), market)
    pd.testing.assert_frame_equal(a, b)
    c = generate(GeneratorConfig(n_samples=500, seed=12), market)
    assert not a[FEATURES].equals(c[FEATURES])


def test_vectorised_heuristic_matches_scalar_reference():
    """pfiq.heuristic must equal the scalar port used by the paper (reproduce.py)."""
    import math
    from pfiq.heuristic import heuristic_label
    from pfiq import REPO

    def scalar(row):
        (_, w_max, top3, drift, _, p_vol, sect, days, _, m_vol, m_dd, m_tr) = row
        t = 2.5 * (2.0 / (1.0 + math.exp(-(days - 60.0) / 40.0)) - 1.0)
        d = 0.0
        d += 1.2 if drift > 0.80 else 0.6 if drift > 0.50 else -0.8 if drift < 0.20 else 0
        d += 0.8 if w_max > 0.55 else 0.3 if w_max > 0.40 else -0.5 if w_max < 0.15 else 0
        d += 0.8 if sect > 0.75 else 0.3 if sect > 0.55 else -0.4 if sect < 0.25 else 0
        d += 0.6 if m_dd < -0.20 else 0.3 if m_dd < -0.10 else -0.4 if m_dd > 0.05 else 0
        d += -0.4 if m_tr == 0 else 0
        d += 0.5 if m_vol > 0.025 else -0.3 if m_vol < 0.008 else 0
        d += 0.4 if p_vol > 0.025 else -0.2 if p_vol < 0.005 else 0
        d += 0.4 if top3 > 0.85 else 0
        s = max(-2.5, min(2.5, t)) + max(-2.5, min(2.5, d))
        return 1 if 1 / (1 + math.exp(-s)) >= 0.5 else 0

    X = pd.read_csv(REPO / "apps" / "model-service" / "demo-dataset.csv")[FEATURES].to_numpy()[:5000]
    np.testing.assert_array_equal(heuristic_label(X), np.array([scalar(r) for r in X]))
