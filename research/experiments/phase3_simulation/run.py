"""Phase 3 — realistic simulation (constituent mode) and label-assumption sensitivity.

Usage: research/.venv/bin/python research/experiments/phase3_simulation/run.py [config]

1. Generate the constituent-mode corpus: holdings drawn from point-in-time NIFTY 50
   members, drift and forward returns from REAL adjusted closes, ex-ante variance
   from a shrunk trailing covariance known at the decision date.
2. Evaluate it with the Phase 1 protocol and compare with the factor-mode corpus.
3. Sensitivity grid over transaction cost c and risk aversion A for BOTH corpora:
   prevalence, LR test AUC/MCC/Brier, predicted rebalancing frequency; plus
   cross-assumption transfer of the baseline model.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from sklearn.metrics import roc_auc_score  # noqa: E402

from pfiq import FEATURES, RESEARCH  # noqa: E402
from pfiq.generator import GeneratorConfig, generate, relabel  # noqa: E402
from pfiq.heuristic import heuristic_label  # noqa: E402
from pfiq.lr import Scaler, fit_exact, lam_for, predict_proba  # noqa: E402
from pfiq.market import load_market  # noqa: E402
from pfiq.metrics import block_bootstrap_auc, classification_metrics  # noqa: E402
from pfiq.runlog import dump, environment, load_config, sha256_file  # noqa: E402
from pfiq.splits import SplitConfig, assert_no_leakage, chronological_split  # noqa: E402
from pfiq.universe import ConstituentUniverse  # noqa: E402


def evaluate(df, idx, y, C):
    X = df[FEATURES].to_numpy()
    tr, va, te = idx["train"], idx["validation"], idx["test"]
    sc = Scaler.fit(X[tr])
    th = fit_exact(sc.transform(X[tr]), y[tr].astype(float), lam_for(C, len(tr)))
    p_va, p_te = predict_proba(th, sc.transform(X[va])), predict_proba(th, sc.transform(X[te]))
    return sc, th, p_va, p_te


def main(cfg_path: Path) -> None:
    t0 = time.time()
    cfg = load_config(cfg_path)
    market = load_market()
    universe = ConstituentUniverse.load(market)
    g = cfg["constituent_generator"]
    gcfg = GeneratorConfig(**{**g, "elapsed_range": tuple(g["elapsed_range"])})
    dfc = generate(gcfg, market, universe)
    out = RESEARCH / cfg["dataset_out"]
    dfc.to_csv(out, index=False)
    dfc = pd.read_csv(out)
    dff = pd.read_csv(RESEARCH / cfg["factor_dataset"])
    scfg = SplitConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in cfg["split"].items()})
    C = cfg["C"]
    res = {"universe": {
        "symbols_with_prices": len(universe.symbols),
        "symbols_missing": [c["symbol"] for c in universe.coverage if c["status"] != "OK"],
        "eligible_members_per_session": {
            "min": int(min(len(universe.eligible(i)) for i in range(len(market)))),
            "mean": float(np.mean([len(universe.eligible(i)) for i in range(len(market))]))},
    }, "modes": {}, "sensitivity": [], "transfer": []}

    for mode, df in (("factor", dff), ("constituent", dfc)):
        idx, rep = chronological_split(df, market, scfg)
        assert_no_leakage(df, idx)
        y = df["rebalancing_label"].to_numpy()
        sc, th, p_va, p_te = evaluate(df, idx, y, C)
        te = idx["test"]
        X = df[FEATURES].to_numpy()
        y_rule = heuristic_label(X)
        _, _, _, pr_te = evaluate(df, idx, y_rule, C)
        res["modes"][mode] = {
            "rows": len(df), "positive_rate": float(y.mean()),
            "split": {p: r["kept"] for p, r in rep["partitions"].items()},
            "positive_rate_by_partition": {p: r["positive_rate"] for p, r in rep["partitions"].items()},
            "validation": classification_metrics(y[idx["validation"]], p_va),
            "test": classification_metrics(y[te], p_te),
            "test_auc_block_bootstrap_by_date": block_bootstrap_auc(y[te], p_te, df["decision_date"].to_numpy()[te], **cfg["bootstrap"]),
            "coef": th[:-1], "intercept": th[-1], "scaler_mean": sc.mean, "scaler_std": sc.std,
            "rule_label_test_auc": float(roc_auc_score(y_rule[te], pr_te)),
            "degeneracy_gap": float(roc_auc_score(y_rule[te], pr_te) - roc_auc_score(y[te], p_te)),
            "feature_means": dict(zip(FEATURES, X.mean(0).tolist())),
            "feature_stds": dict(zip(FEATURES, X.std(0).tolist())),
            "ce_component_means": {k: float(df[k].mean()) for k in ("ce_return_gain", "ce_variance_gain", "turnover_l1")},
        }
        # transfer: the baseline-label model scored against labels under other assumptions
        X_te = X[te]
        p_base = predict_proba(th, sc.transform(X_te))
        for A in cfg["risk_aversions"]:
            for c in cfg["costs"]:
                yl = relabel(df, A, c)
                _, _, pv, pt = evaluate(df, idx, yl, C)
                m = classification_metrics(yl[te], pt)
                res["sensitivity"].append({
                    "mode": mode, "risk_aversion": A, "cost": c,
                    "positive_rate_all": float(yl.mean()), "positive_rate_train": float(yl[idx["train"]].mean()),
                    "positive_rate_test": float(yl[te].mean()),
                    "test_auc": m["auc"], "test_mcc": m["mcc"], "test_brier": m["brier"], "test_ece": m["ece"],
                    "val_auc": float(roc_auc_score(yl[idx["validation"]], pv)),
                    "predicted_rebalance_rate_test": float((pt >= 0.5).mean()),
                    "agreement_with_baseline_label": float((yl == y).mean())})
                if len(set(yl[te])) == 2:
                    res["transfer"].append({"mode": mode, "risk_aversion": A, "cost": c,
                                            "baseline_model_auc_on_these_labels": float(roc_auc_score(yl[te], p_base))})
        print(f"[{time.time() - t0:5.0f}s] {mode}: test AUC {res['modes'][mode]['test']['auc']:.4f}", flush=True)

    # cross-mode: factor-trained model applied to constituent test rows (does it transfer to real returns?)
    fi, _ = chronological_split(dff, market, scfg)
    ci, _ = chronological_split(dfc, market, scfg)
    yf, yc = dff["rebalancing_label"].to_numpy(), dfc["rebalancing_label"].to_numpy()
    scf, thf, _, _ = evaluate(dff, fi, yf, C)
    p_cross = predict_proba(thf, scf.transform(dfc[FEATURES].to_numpy()[ci["test"]]))
    res["cross_mode"] = {"factor_model_on_constituent_test": classification_metrics(yc[ci["test"]], p_cross)}

    dump(res, HERE / "results.json")
    sens = pd.DataFrame(res["sensitivity"])
    (HERE / "tables").mkdir(exist_ok=True)
    sens.to_csv(HERE / "tables" / "sensitivity.csv", index=False)
    pd.DataFrame(res["transfer"]).to_csv(HERE / "tables" / "transfer.csv", index=False)
    dump({"config_file": str(cfg_path), "config": cfg, "generator_config": gcfg.to_dict(),
          "dataset_sha256": sha256_file(out), "factor_dataset_sha256": sha256_file(RESEARCH / cfg["factor_dataset"]),
          "prices_sha256": sha256_file(RESEARCH / "data" / "derived" / "constituent_adjclose.csv.gz"),
          "membership_sha256": sha256_file(RESEARCH / "data" / "reference" / "nifty50_pit.json"),
          "environment": environment(), "runtime_s": time.time() - t0}, HERE / "run_meta.json")
    print(json.dumps({m: {"test_auc": round(v["test"]["auc"], 4), "pos": round(v["positive_rate"], 4),
                          "gap": round(v["degeneracy_gap"], 4)} for m, v in res["modes"].items()}, indent=1))
    print("cross", round(res["cross_mode"]["factor_model_on_constituent_test"]["auc"], 4))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESEARCH / "configs" / "phase3_simulation.json")
