"""Execution engine and financial metrics."""

import numpy as np
import pytest

from pfiq.backtest import (PortfolioSpec, Strategy, block_bootstrap_mean_diff, financial_metrics,
                           rebalance_value, run_backtest)


def _prices(T=300, n=5, seed=0):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, (T, n)), axis=0))


def _spec(n=5):
    t = np.array([0.4, 0.25, 0.15, 0.12, 0.08])[:n]
    return PortfolioSpec(0, "test", np.arange(n), t / t.sum(), np.array([0, 0, 1, 1, 2])[:n])


START = 200  # market index where the price block starts (needs >= 89 for market features)


def test_rebalance_cost_equation_holds_exactly():
    v = np.array([50.0, 30.0, 20.0])
    t = np.array([1 / 3, 1 / 3, 1 / 3])
    for c in (0.0, 0.001, 0.0035, 0.01):
        Vp, traded = rebalance_value(v, t, c)
        assert np.isclose(Vp, v.sum() - c * np.abs(t * Vp - v).sum(), rtol=0, atol=1e-12)
        assert np.isclose(traded, np.abs(t * Vp - v).sum())
    Vp0, traded0 = rebalance_value(v, t, 0.0)
    assert Vp0 == 100.0 and np.isclose(traded0, abs(100 / 3 - 50) + abs(100 / 3 - 30) + abs(100 / 3 - 20))


def test_buy_and_hold_drifts_only_by_asset_returns(market):
    P = _prices()
    s = _spec()
    res = run_backtest(P, market, s, Strategy("A", "buy_and_hold"), START, START + len(P) - 1, cost=0.0035)
    shares = s.targets / P[0]
    np.testing.assert_allclose(res.values, (shares * P).sum(1), rtol=1e-12)
    assert res.rebalance_idx == [] and res.costs == 0 and res.turnover_two_sided == 0


def test_signals_execute_one_session_later(market):
    P = _prices(T=20)
    res = run_backtest(P, market, _spec(), Strategy("B", "calendar", period=5), START, START + 19, cost=0.0)
    # signal when 5 sessions have elapsed (close of day 5) -> executed at day 6, then every 6 days
    assert res.rebalance_idx == [START + 6, START + 12, START + 18]


def test_no_look_ahead_in_execution(market):
    """Changing prices after session k cannot change values or decisions up to k."""
    P = _prices()
    s = _spec()
    th = np.r_[np.random.default_rng(1).normal(size=12) * 0.5, 0.0]
    strat = Strategy("D", "ml", theta=th, scaler_mean=np.zeros(12), scaler_std=np.ones(12), threshold=0.6)
    a = run_backtest(P, market, s, strat, START, START + len(P) - 1, cost=0.0035)
    k = 150
    P2 = P.copy()
    P2[k + 1:] *= 1.3
    b = run_backtest(P2, market, s, strat, START, START + len(P) - 1, cost=0.0035)
    np.testing.assert_array_equal(a.values[:k + 1], b.values[:k + 1])
    assert [i for i in a.rebalance_idx if i <= START + k + 1] == [i for i in b.rebalance_idx if i <= START + k + 1]


def test_ml_threshold_extremes(market):
    P = _prices(T=60)
    s = _spec()
    th = np.r_[np.zeros(12), 0.0]  # p = 0.5 everywhere
    kw = dict(theta=th, scaler_mean=np.zeros(12), scaler_std=np.ones(12))
    never = run_backtest(P, market, s, Strategy("D", "ml", threshold=0.51, **kw), START, START + 59, cost=0.0035)
    hold = run_backtest(P, market, s, Strategy("A", "buy_and_hold"), START, START + 59, cost=0.0035)
    np.testing.assert_allclose(never.values, hold.values)
    always = run_backtest(P, market, s, Strategy("D", "ml", threshold=0.5, **kw), START, START + 59, cost=0.0035)
    assert len(always.rebalance_idx) == 59  # every session after the first


def test_costs_reduce_value_and_are_accounted(market):
    P = _prices()
    s = _spec()
    st = Strategy("B", "calendar", period=10)
    free = run_backtest(P, market, s, st, START, START + len(P) - 1, cost=0.0)
    paid = run_backtest(P, market, s, st, START, START + len(P) - 1, cost=0.005)
    assert free.rebalance_idx == paid.rebalance_idx
    assert paid.values[-1] < free.values[-1]
    assert paid.costs > 0
    # each event costs c * traded_k and adds traded_k / V_k to turnover, so
    # c * turnover * min(V) <= total cost <= c * turnover * max(V)
    lo = 0.005 * paid.turnover_two_sided * paid.values.min()
    hi = 0.005 * paid.turnover_two_sided * paid.values.max()
    assert lo <= paid.costs <= hi


def test_financial_metrics_on_known_series():
    v = np.array([100.0, 110.0, 99.0, 108.9])
    m = financial_metrics(v)
    assert np.isclose(m["max_drawdown"], 99 / 110 - 1)
    years = 3 / 252
    assert np.isclose(m["cagr"], (108.9 / 100) ** (1 / years) - 1)
    r = np.array([0.1, -0.1, 0.1])
    assert np.isclose(m["annualized_volatility"], r.std(ddof=1) * np.sqrt(252))
    flat = financial_metrics(np.full(10, 5.0))
    assert flat["max_drawdown"] == 0 and np.isnan(flat["sharpe"])


def test_block_bootstrap_ci_contains_mean():
    x = np.random.default_rng(0).normal(0.001, 0.01, 800)
    b = block_bootstrap_mean_diff(x, n_boot=500)
    assert b["ci95"][0] < b["mean"] < b["ci95"][1]


def test_target_band_fires_on_target_relative_drift_only(market):
    P = _prices(T=200)
    s = _spec()
    res = run_backtest(P, market, s, Strategy("C2", "target_band", drift=0.20), START, START + 199, cost=0.0)
    # immediately after a rebalance weights equal targets, so it cannot fire on consecutive sessions
    assert all(b - a > 1 for a, b in zip(res.rebalance_idx, res.rebalance_idx[1:]))


def test_paper_band_rule_is_degenerate_for_unequal_targets(market):
    """Documented defect: with concentrated targets the equal-weight drift rule is
    already true at the target weights, so it fires every session."""
    P = _prices(T=50)
    s = _spec()  # targets 0.40/0.25/... -> drift from equal > 0.20, max weight 0.40 > 0.35
    res = run_backtest(P, market, s, Strategy("C", "drift_band"), START, START + 49, cost=0.0)
    assert len(res.rebalance_idx) == 49
