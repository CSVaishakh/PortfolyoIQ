"""Constituent mode: point-in-time membership, no substitution, no look-ahead."""

import copy

import numpy as np
import pandas as pd
import pytest

from pfiq import FEATURES
from pfiq.generator import GeneratorConfig, generate, relabel
from pfiq.universe import PRICES_PATH, ConstituentUniverse, load_pit

pytestmark = pytest.mark.skipif(not PRICES_PATH.exists(),
                                reason="constituent prices not fetched (scripts/fetch_constituent_prices.py)")


@pytest.fixture(scope="module")
def uni(market):
    return ConstituentUniverse.load(market)


@pytest.fixture(scope="module")
def cfg():
    return GeneratorConfig(mode="constituent", n_samples=300, seed=11)


def test_membership_table_has_fifty_members_per_period():
    pit = load_pit()
    assert all(len(p["members"]) == 50 for p in pit["periods"])


def test_eligible_names_are_point_in_time_members(uni, market):
    pit = load_pit()
    froms = [pd.Timestamp(p["from"]) for p in pit["periods"]]
    for i in range(0, len(market), 97):
        k = int(np.searchsorted(froms, market.dates[i], side="right")) - 1
        members = set(pit["periods"][k]["members"])
        got = {uni.symbols[j] for j in uni.eligible(i)}
        assert got <= members                       # never a non-member
        assert len(got) >= 43                       # missing names shrink, never substitute


def test_missing_symbols_are_not_substituted(uni):
    pit = load_pit()
    missing = set(pit["symbols"]) - set(uni.symbols)
    assert missing == {"CAIRN", "HDFC", "IDFC", "JPASSOCIAT", "RANBAXY", "RELCAPITAL", "STER"}


def test_generation_is_deterministic(cfg, market, uni):
    a = generate(cfg, market, uni)
    b = generate(cfg, market, uni)
    pd.testing.assert_frame_equal(a, b)


def test_features_do_not_depend_on_prices_after_decision_date(cfg, market, uni):
    """Corrupt every price after a cut-off; rows decided on or before it must keep
    identical features (labels may change: they legitimately use the future)."""
    base = generate(cfg, market, uni)
    cut = int(base["d_idx"].median())
    u2 = copy.copy(uni)
    u2.prices = uni.prices.copy()
    u2.prices[cut + 1:] *= np.random.default_rng(0).uniform(0.5, 1.5, u2.prices[cut + 1:].shape)
    alt = generate(cfg, market, u2)
    early = base["d_idx"] <= cut
    assert early.sum() > 50
    np.testing.assert_array_equal(base.loc[early, FEATURES].to_numpy(), alt.loc[early, FEATURES].to_numpy())
    # and the corruption is not a no-op for the forward-looking label inputs
    assert not np.allclose(base.loc[early, "ce_return_gain"], alt.loc[early, "ce_return_gain"])


def test_constituent_rows_have_no_simulated_reversion(cfg, market, uni):
    df = generate(cfg, market, uni)
    assert df["reversion_kappa"].isna().all()
    np.testing.assert_allclose(relabel(df, cfg.risk_aversion, cfg.cost), df["rebalancing_label"])
