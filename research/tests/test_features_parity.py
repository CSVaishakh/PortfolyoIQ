"""The research generator computes the SAME 12 features as the production client."""

import numpy as np

from pfiq.features import portfolio_features


def test_market_series_matches_client_parser(market, ts_oracle):
    res = ts_oracle({"marketIdx": [0], "portfolios": []})
    assert res["nRows"] == len(market)  # same 28 empty-close rows dropped


def test_market_features_match_typescript(market, ts_oracle):
    rng = np.random.default_rng(1)
    idx = sorted({0, 88, 89, 90, len(market) - 1, *rng.integers(89, len(market), 300).tolist()})
    res = ts_oracle({"marketIdx": idx, "portfolios": []})
    for i, ts in zip(idx, res["market"]):
        if i < 89:
            assert ts is None and np.isnan(market.ret30[i])
            continue
        np.testing.assert_allclose(market.features(i), ts, rtol=0, atol=1e-12, err_msg=f"idx {i}")


def test_portfolio_features_match_typescript(ts_oracle):
    rng = np.random.default_rng(2)
    reqs, py = [], []
    for _ in range(200):
        n = int(rng.integers(1, 40))
        qty = rng.integers(1, 500, n).astype(float)
        buy = rng.uniform(50, 3000, n)
        cur = buy * np.exp(rng.normal(0, 0.3, n))
        sectors = rng.integers(0, 6, n)
        reqs.append({"holdings": [
            {"symbol": f"S{j}", "sector": f"sec{sectors[j]}", "investment_volume": qty[j],
             "current_price": cur[j], "avg_buy_price": buy[j]} for j in range(n)]})
        v = qty * cur
        py.append(portfolio_features(v / v.sum(), cur / buy - 1.0, sectors))
    res = ts_oracle({"marketIdx": [], "portfolios": reqs})
    np.testing.assert_allclose(np.array(py), np.array(res["portfolio"]), rtol=1e-12, atol=1e-12)
