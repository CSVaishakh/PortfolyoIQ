"""Phase 4 — portfolio-level backtest of A buy-and-hold, B calendar (90 sessions),
C drift band, D ML detector, on real constituent prices.

Usage: research/.venv/bin/python research/experiments/phase4_backtesting/run.py [config]

Protocol
  * ML models are trained only on decisions dated <= 2019 (Phase 1/3 train partitions).
  * The decision threshold is chosen on a VALIDATION backtest (2020-2022, its own
    portfolio sample) by maximising the mean realised net-of-cost certainty
    equivalent (the label's own objective); it is frozen before the test period.
  * Test: 2023-01 .. 2026-07, a different portfolio sample, every strategy run on the
    SAME portfolios and prices (paired comparison).
  * Uncertainty: cross-portfolio bootstrap of paired differences AND circular block
    bootstrap over time of the average portfolio's daily return difference.
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from pfiq import FEATURES, RESEARCH, SPEC_PATH  # noqa: E402
from pfiq.backtest import (Strategy, TRADING_DAYS, block_bootstrap_mean_diff, ce_utility,  # noqa: E402
                           financial_metrics, price_block, run_backtest, sample_portfolios)
from pfiq.generator import BASKETS, relabel  # noqa: E402
from pfiq.lr import Scaler, fit_exact, lam_for  # noqa: E402
from pfiq.market import load_market  # noqa: E402
from pfiq.runlog import dump, environment, load_config, sha256_file  # noqa: E402
from pfiq.splits import SplitConfig, chronological_split  # noqa: E402
from pfiq.universe import ConstituentUniverse  # noqa: E402

_G = {}


def _init(cfg):
    m = load_market()
    _G["market"], _G["universe"], _G["cfg"] = m, ConstituentUniverse.load(m), cfg


def _period(market, a, b):
    lo = market.index_of(a)
    hi = int(market.dates.searchsorted(pd.Timestamp(b), side="right")) - 1
    return lo, hi


def _sim(args):
    """Worker: run a list of strategies on one portfolio; return values + stats."""
    spec, strategies, lo, hi, cost, keep_values = args
    market, universe = _G["market"], _G["universe"]
    P = price_block(universe, spec, lo, hi)
    out = {}
    for s in strategies:
        r = run_backtest(P, market, spec, s, lo, hi, cost)
        out[s.name] = {"values": r.values if keep_values else None, "final": r.values[-1],
                       "n_rebalances": len(r.rebalance_idx), "turnover": r.turnover_two_sided,
                       "costs": r.costs, "metrics": financial_metrics(r.values, _G["cfg"]["rf_annual"]),
                       "metrics_rf0": financial_metrics(r.values, 0.0),
                       "ce": ce_utility(r.values, _G["cfg"]["risk_aversion_eval"]), "rebalance_idx": r.rebalance_idx}
    return spec.pid, spec.basket, out


def ml_strategy(name, theta, sc, thr):
    return Strategy(name, "ml", theta=np.asarray(theta, float), scaler_mean=np.asarray(sc.mean, float),
                    scaler_std=np.asarray(sc.std, float), threshold=thr)


def train_constituent(df, idx, A, c, C):
    y = relabel(df, A, c)
    X = df[FEATURES].to_numpy()
    tr = idx["train"]
    sc = Scaler.fit(X[tr])
    th = fit_exact(sc.transform(X[tr]), y[tr].astype(float), lam_for(C, len(tr)))
    return sc, th


def run_many(pool, specs, strategies, lo, hi, cost, keep_values=False):
    res = list(pool.map(_sim, [(s, strategies, lo, hi, cost, keep_values) for s in specs], chunksize=4))
    return res


def select_threshold(pool, specs, model_name, theta, sc, grid, lo, hi, cost, A):
    """Choose the threshold on VALIDATION portfolios by the mean realised net-of-cost
    certainty equivalent at risk aversion A (the label's objective). Utilities are
    computed in this process from the returned equity curves, so every scenario uses
    its own A. Ties go to the higher threshold (fewer trades)."""
    strategies = [ml_strategy(f"{model_name}@{t:.2f}", theta, sc, t) for t in grid]
    res = list(pool.map(_sim_values, [(s, strategies, lo, hi, cost) for s in specs], chunksize=4))
    rows = []
    for t, s in zip(grid, strategies):
        vals = [r[s.name][0] for r in res]
        rows.append({"threshold": t,
                     "mean_ce": float(np.mean([ce_utility(v, A) for v in vals])),
                     "mean_sharpe": float(np.nanmean([financial_metrics(v, 0.0)["sharpe"] for v in vals])),
                     "mean_rebalances": float(np.mean([r[s.name][1] for r in res]))})
    best = max(rows, key=lambda r: (round(r["mean_ce"], 12), r["threshold"]))
    best_sharpe = max(rows, key=lambda r: (r["mean_sharpe"], r["threshold"]))
    return best["threshold"], rows, best_sharpe["threshold"]


def summarise(res, names, rf_key="metrics"):
    keys = ["annualized_return", "cagr", "annualized_volatility", "sharpe", "sortino", "max_drawdown", "calmar", "final_value"]
    out = {}
    for n in names:
        vals = {k: np.array([r[2][n][rf_key][k] for r in res], float) for k in keys}
        out[n] = {k: {"mean": float(np.nanmean(v)), "median": float(np.nanmedian(v))} for k, v in vals.items()}
        out[n]["n_rebalances"] = {"mean": float(np.mean([r[2][n]["n_rebalances"] for r in res])),
                                  "median": float(np.median([r[2][n]["n_rebalances"] for r in res]))}
        out[n]["turnover_two_sided"] = {"mean": float(np.mean([r[2][n]["turnover"] for r in res]))}
        out[n]["total_costs_per_unit_initial"] = {"mean": float(np.mean([r[2][n]["costs"] for r in res]))}
        out[n]["ce_utility"] = {"mean": float(np.mean([r[2][n]["ce"] for r in res]))}
    return out


def paired(res, a, b, key, boot):
    rng = np.random.default_rng(boot["seed"])
    d = np.array([r[2][a]["metrics"][key] - r[2][b]["metrics"][key] for r in res], float)
    d = d[np.isfinite(d)]
    bs = np.array([rng.choice(d, len(d)).mean() for _ in range(boot["n_boot"])])
    return {"mean_diff": float(d.mean()), "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "share_positive": float((d > 0).mean()), "n": int(len(d))}


def main(cfg_path: Path) -> None:
    t0 = time.time()
    cfg = load_config(cfg_path)
    cfg["risk_aversion_eval"] = cfg["risk_aversion"]
    market = load_market()
    universe = ConstituentUniverse.load(market)
    vlo, vhi = _period(market, *cfg["validation_period"])
    tlo, thi = _period(market, *cfg["test_period"])
    v_specs = sample_portfolios(universe, vlo, cfg["n_portfolios_validation"], cfg["portfolio_seed_validation"], cfg["basket_shares"], BASKETS)
    t_specs = sample_portfolios(universe, tlo, cfg["n_portfolios_test"], cfg["portfolio_seed_test"], cfg["basket_shares"], BASKETS)

    # deployed (factor-trained) model = contract v2
    spec = json.loads(SPEC_PATH.read_text())
    p1 = json.loads((RESEARCH / "experiments" / "phase1_temporal" / "results.json").read_text())
    sc_f = Scaler(np.array(spec["scalerMean"]), np.array(spec["scalerStd"]))
    th_f = np.r_[p1["primary"]["coef"], p1["primary"]["intercept"]]
    # constituent-trained model
    dfc = pd.read_csv(RESEARCH / cfg["constituent_dataset"])
    scfg = SplitConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in cfg["split"].items()})
    idx_c, _ = chronological_split(dfc, market, scfg)
    sc_c, th_c = train_constituent(dfc, idx_c, cfg["risk_aversion"], cfg["cost"], cfg["C"])

    base = [Strategy("A_buy_and_hold", "buy_and_hold"), Strategy("B_calendar_90", "calendar", period=cfg["calendar_period"]),
            Strategy("C_drift_band", "drift_band", drift=cfg["band"]["drift"], wmax=cfg["band"]["wmax"]),
            Strategy("C2_target_band", "target_band", drift=cfg["target_band"])]
    results = {"periods": {"validation": [str(market.dates[vlo].date()), str(market.dates[vhi].date())],
                           "test": [str(market.dates[tlo].date()), str(market.dates[thi].date())]}}
    with ProcessPoolExecutor(cfg["workers"], initializer=_init, initargs=(cfg,)) as pool:
        thr_f, rows_f, thr_f_sh = select_threshold(pool, v_specs, "D_factor", th_f, sc_f, cfg["threshold_grid"], vlo, vhi, cfg["cost"], cfg["risk_aversion"])
        thr_c, rows_c, thr_c_sh = select_threshold(pool, v_specs, "D_constituent", th_c, sc_c, cfg["threshold_grid"], vlo, vhi, cfg["cost"], cfg["risk_aversion"])
        results["threshold_selection"] = {"D_factor": {"selected": thr_f, "sharpe_optimal": thr_f_sh, "grid": rows_f},
                                          "D_constituent": {"selected": thr_c, "sharpe_optimal": thr_c_sh, "grid": rows_c}}
        print(f"[{time.time() - t0:5.0f}s] thresholds: factor {thr_f} constituent {thr_c}", flush=True)
        # validation-period baselines (for reference only)
        vres = run_many(pool, v_specs, base + [ml_strategy("D_factor", th_f, sc_f, thr_f),
                                               ml_strategy("D_constituent", th_c, sc_c, thr_c)], vlo, vhi, cfg["cost"])
        results["validation_summary"] = summarise(vres, [s.name for s in base] + ["D_factor", "D_constituent"])

        # ---------------- frozen test ----------------
        test_strats = base + [ml_strategy("D_factor", th_f, sc_f, thr_f), ml_strategy("D_constituent", th_c, sc_c, thr_c),
                              ml_strategy("D_constituent_p0.50_unselected", th_c, sc_c, 0.5)]
        names = [s.name for s in test_strats]
        tres = run_many(pool, t_specs, test_strats, tlo, thi, cfg["cost"], keep_values=True)
        results["test_summary"] = summarise(tres, names)
        results["test_summary_rf0"] = summarise(tres, names, "metrics_rf0")
        print(f"[{time.time() - t0:5.0f}s] test done", flush=True)

        # paired comparisons
        boot = cfg["bootstrap"]
        cmp = {}
        for d in ("D_factor", "D_constituent"):
            for b in ("A_buy_and_hold", "B_calendar_90", "C_drift_band", "C2_target_band"):
                cmp[f"{d}-{b}"] = {k: paired(tres, d, b, k, boot) for k in ("sharpe", "cagr", "max_drawdown", "annualized_volatility")}
        cmp["B_calendar_90-A_buy_and_hold"] = {k: paired(tres, "B_calendar_90", "A_buy_and_hold", k, boot) for k in ("sharpe", "cagr", "max_drawdown")}
        cmp["C_drift_band-A_buy_and_hold"] = {k: paired(tres, "C_drift_band", "A_buy_and_hold", k, boot) for k in ("sharpe", "cagr", "max_drawdown")}
        results["paired_cross_portfolio"] = cmp

        # average portfolio (equal-weight across portfolios of normalised equity) and time block bootstrap
        curves = {n: np.mean([r[2][n]["values"] / r[2][n]["values"][0] for r in tres], axis=0) for n in names}
        rets = {n: c[1:] / c[:-1] - 1 for n, c in curves.items()}
        tb = {}
        for d in ("D_factor", "D_constituent"):
            for b in ("A_buy_and_hold", "B_calendar_90", "C_drift_band", "C2_target_band"):
                x = rets[d] - rets[b]
                r_ = block_bootstrap_mean_diff(x, boot["block"], boot["n_boot"], boot["seed"])
                tb[f"{d}-{b}"] = {"mean_daily_return_diff": r_["mean"], "annualized_diff": r_["mean"] * TRADING_DAYS,
                                  "ci95_annualized": [v * TRADING_DAYS for v in r_["ci95"]], "p_ci_inversion": r_["p_two_sided"]}
        results["time_block_bootstrap"] = tb
        results["average_portfolio_metrics"] = {n: financial_metrics(c, cfg["rf_annual"]) for n, c in curves.items()}

        # regimes: calendar years of the test period
        dates = market.dates[tlo:thi + 1]
        reg = {}
        for yr in sorted(set(dates.year)):
            m = np.flatnonzero(dates.year == yr)
            if len(m) < 40:
                continue
            reg[str(yr)] = {n: financial_metrics(curves[n][m[0]:m[-1] + 1], cfg["rf_annual"]) for n in names}
            reg[str(yr)]["nifty_return"] = float(market.close[tlo + m[-1]] / market.close[tlo + m[0]] - 1)
        results["regimes"] = reg

        # profiles
        prof = {}
        for bsk in BASKETS:
            sel = [r for r in tres if r[1] == bsk]
            if sel:
                prof[bsk] = {"n": len(sel), **{n: {"sharpe_mean": float(np.nanmean([r[2][n]["metrics"]["sharpe"] for r in sel])),
                                                   "cagr_mean": float(np.mean([r[2][n]["metrics"]["cagr"] for r in sel])),
                                                   "mdd_mean": float(np.mean([r[2][n]["metrics"]["max_drawdown"] for r in sel])),
                                                   "rebalances_mean": float(np.mean([r[2][n]["n_rebalances"] for r in sel]))}
                                                for n in names}}
        results["profiles"] = prof

        # curves for figures
        dd = {n: (c / np.maximum.accumulate(c) - 1).tolist() for n, c in curves.items()}
        w = cfg["rolling_window"]
        roll = {}
        rf_d = (1 + cfg["rf_annual"]) ** (1 / TRADING_DAYS) - 1
        for n, r in rets.items():
            s = pd.Series(r - rf_d)
            roll[n] = (s.rolling(w).mean() / pd.Series(r).rolling(w).std() * np.sqrt(TRADING_DAYS)).tolist()
        dump({"dates": [str(d.date()) for d in dates], "equity": {n: c.tolist() for n, c in curves.items()},
              "drawdown": dd, "rolling_sharpe": roll,
              "per_portfolio": [{"pid": r[0], "basket": r[1], **{n: {"n_rebalances": r[2][n]["n_rebalances"],
                                 "turnover": r[2][n]["turnover"], "costs": r[2][n]["costs"],
                                 "sharpe": r[2][n]["metrics"]["sharpe"], "cagr": r[2][n]["metrics"]["cagr"],
                                 "max_drawdown": r[2][n]["metrics"]["max_drawdown"]} for n in names}} for r in tres]},
             HERE / "curves.json")

        # ---------------- sensitivity: cost and risk aversion (model retrained, threshold re-selected) ----------------
        sens = []
        scen = [(c, cfg["risk_aversion"]) for c in cfg["cost_sensitivity"]] + \
               [(cfg["cost"], A) for A in cfg["risk_aversion_sensitivity"] if A != cfg["risk_aversion"]]
        for c, A in scen:
            sc_s, th_s = train_constituent(dfc, idx_c, A, c, cfg["C"])
            thr_s, rows_s, _ = select_threshold(pool, v_specs, "D", th_s, sc_s, cfg["threshold_grid"], vlo, vhi, c, A)
            sres = run_many(pool, t_specs, base + [ml_strategy("D_constituent", th_s, sc_s, thr_s)], tlo, thi, c, keep_values=False)
            ssum = summarise(sres, [s.name for s in base] + ["D_constituent"])
            sens.append({"cost": c, "risk_aversion": A, "threshold": thr_s,
                         **{f"{n}|{k}": ssum[n][k]["mean"] for n in ssum for k in ("sharpe", "cagr", "max_drawdown", "n_rebalances", "turnover_two_sided", "total_costs_per_unit_initial")},
                         "D-A_sharpe": paired(sres, "D_constituent", "A_buy_and_hold", "sharpe", boot)["mean_diff"],
                         "D-B_sharpe": paired(sres, "D_constituent", "B_calendar_90", "sharpe", boot)["mean_diff"],
                         "D-C_sharpe": paired(sres, "D_constituent", "C_drift_band", "sharpe", boot)["mean_diff"],
                         "D-C2_sharpe": paired(sres, "D_constituent", "C2_target_band", "sharpe", boot)["mean_diff"],
                         "D-A_sharpe_ci95": paired(sres, "D_constituent", "A_buy_and_hold", "sharpe", boot)["ci95"]})
            print(f"[{time.time() - t0:5.0f}s] sensitivity c={c} A={A} thr={thr_s}", flush=True)
        results["sensitivity"] = sens

    dump(results, HERE / "results.json")
    (HERE / "tables").mkdir(exist_ok=True)
    rows = []
    for n, s in results["test_summary"].items():
        rows.append({"strategy": n, **{k: s[k]["mean"] for k in s}})
    pd.DataFrame(rows).to_csv(HERE / "tables" / "test_summary_mean.csv", index=False)
    pd.DataFrame(sens).to_csv(HERE / "tables" / "sensitivity.csv", index=False)
    dump({"config_file": str(cfg_path), "config": cfg, "environment": environment(), "runtime_s": time.time() - t0,
          "constituent_dataset_sha256": sha256_file(RESEARCH / cfg["constituent_dataset"]),
          "prices_sha256": sha256_file(RESEARCH / "data" / "derived" / "constituent_adjclose.csv.gz"),
          "spec_sha256": sha256_file(SPEC_PATH)}, HERE / "run_meta.json")
    print(json.dumps({n: {k: round(s[k]["mean"], 4) for k in ("sharpe", "cagr", "max_drawdown", "n_rebalances")}
                      for n, s in results["test_summary"].items()}, indent=1))


def _sim_values(args):
    spec, strategies, lo, hi, cost = args
    P = price_block(_G["universe"], spec, lo, hi)
    out = {}
    for st in strategies:
        r = run_backtest(P, _G["market"], spec, st, lo, hi, cost)
        out[st.name] = (r.values, len(r.rebalance_idx))
    return out


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESEARCH / "configs" / "phase4_backtesting.json")
