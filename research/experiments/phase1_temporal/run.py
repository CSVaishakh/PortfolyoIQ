"""Phase 1 — dated dataset v2, chronological evaluation with purging/embargo.

Usage:  research/.venv/bin/python research/experiments/phase1_temporal/run.py [config]

Writes into research/experiments/phase1_temporal/:
  results.json   every metric below      split_report.json   purge/embargo accounting
  run_meta.json  config + environment    tables/*.csv        paper-ready tables
and the dataset to research/data/derived/dataset_v2_factor.csv.gz.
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

from sklearn.calibration import CalibratedClassifierCV  # noqa: E402
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402
from sklearn.svm import SVC  # noqa: E402

from pfiq import FEATURES, RESEARCH  # noqa: E402
from pfiq.generator import GeneratorConfig, generate  # noqa: E402
from pfiq.heuristic import heuristic_label, rule_band, rule_calendar  # noqa: E402
from pfiq.lr import Scaler, fit_exact, lam_for, predict_proba  # noqa: E402
from pfiq.market import load_market  # noqa: E402
from pfiq.metrics import block_bootstrap_auc, classification_metrics  # noqa: E402
from pfiq.runlog import dump, environment, load_config, sha256_file  # noqa: E402
from pfiq.splits import SplitConfig, assert_no_leakage, chronological_split  # noqa: E402

LEGACY_SPEC = RESEARCH / "experiments" / "phase0_baseline" / "feature-spec.v1.json"


def fit_lr(X, y, C):
    sc = Scaler.fit(X)
    th = fit_exact(sc.transform(X), y.astype(float), lam_for(C, len(y)))
    return sc, th


def lr_eval(X_tr, y_tr, X_ev, y_ev, C, threshold=0.5, scaler=None):
    if scaler is None:
        sc, th = fit_lr(X_tr, y_tr, C)
    else:
        sc = scaler
        th = fit_exact(sc.transform(X_tr), y_tr.astype(float), lam_for(C, len(y_tr)))
    p = predict_proba(th, sc.transform(X_ev))
    return classification_metrics(y_ev, p, threshold), p, sc, th


def main(cfg_path: Path) -> None:
    t_start = time.time()
    cfg = load_config(cfg_path)
    market = load_market()
    gcfg = GeneratorConfig(**{**cfg["generator"], "elapsed_range": tuple(cfg["generator"]["elapsed_range"])})
    df = generate(gcfg, market)
    out_csv = RESEARCH / cfg["dataset_out"]
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)  # full precision
    df = pd.read_csv(out_csv)  # every result below is computed from the saved artifact

    X = df[FEATURES].to_numpy()
    y = df["rebalancing_label"].to_numpy()
    C, thr = cfg["model"]["C"], cfg["model"]["threshold"]
    scfg = SplitConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in cfg["split"].items()})
    idx, split_report = chronological_split(df, market, scfg)
    assert_no_leakage(df, idx)
    tr, va, te = idx["train"], idx["validation"], idx["test"]
    res = {"dataset": {"rows": len(df), "positive_rate": float(y.mean()),
                       "decision_dates": [df["decision_date"].min(), df["decision_date"].max()],
                       "distinct_decision_dates": int(df["decision_date"].nunique()),
                       "sha256": sha256_file(out_csv)}}

    # ---------------- primary: chronological + purge + embargo, train-only scaler ----------------
    m_val, p_val, sc, th = lr_eval(X[tr], y[tr], X[va], y[va], C, thr)
    m_test = classification_metrics(y[te], predict_proba(th, sc.transform(X[te])), thr)
    p_te = predict_proba(th, sc.transform(X[te]))
    res["primary"] = {
        "validation": m_val, "test": m_test,
        "coef": th[:-1], "intercept": th[-1],
        "scaler_mean": sc.mean, "scaler_std": sc.std,
        "test_auc_block_bootstrap_by_date": block_bootstrap_auc(y[te], p_te, df["decision_date"].to_numpy()[te],
                                                               **cfg["bootstrap"]),
    }
    years = df["decision_date"].str[:4].to_numpy()
    res["primary"]["test_auc_by_year"] = {
        yr: float(roc_auc_score(y[te][years[te] == yr], p_te[years[te] == yr]))
        for yr in sorted(set(years[te])) if len(set(y[te][years[te] == yr])) == 2}

    # ---------------- comparison of evaluation protocols on the SAME dated rows ----------------
    legacy = json.loads(LEGACY_SPEC.read_text())
    legacy_sc = Scaler(np.array(legacy["scalerMean"]), np.array(legacy["scalerStd"]))
    protocols = {}
    n = len(df)
    a, b = int(n * 0.6), int(n * 0.8)
    rows = np.arange(n)                 # generation order = original "source-row order"
    protocols["row_order_60_20_20_legacy_scaler"] = lr_eval(X[rows[:a]], y[rows[:a]], X[rows[b:]], y[rows[b:]], C, thr, legacy_sc)[0]
    protocols["row_order_60_20_20_train_scaler"] = lr_eval(X[rows[:a]], y[rows[:a]], X[rows[b:]], y[rows[b:]], C, thr)[0]
    perm = np.random.default_rng(cfg["comparators_seed"]).permutation(n)
    protocols["random_shuffle_60_20_20"] = lr_eval(X[perm[:a]], y[perm[:a]], X[perm[b:]], y[perm[b:]], C, thr)[0]
    nop, _ = chronological_split(df, market, SplitConfig(**{**scfg.to_dict(), "embargo": 0, "purge": False}))
    protocols["chronological_no_purge_no_embargo"] = lr_eval(X[nop["train"]], y[nop["train"]], X[nop["test"]], y[nop["test"]], C, thr)[0]
    protocols["chronological_purge_embargo_legacy_scaler"] = lr_eval(X[tr], y[tr], X[te], y[te], C, thr, legacy_sc)[0]
    protocols["chronological_purge_embargo_train_scaler (primary)"] = m_test
    res["protocols"] = protocols
    # A single random split is one draw; report the distribution so protocol
    # differences can be compared against split-to-split noise.
    rnd = []
    for s in range(cfg.get("random_split_repeats", 20)):
        pm = np.random.default_rng(cfg["comparators_seed"] + 1 + s).permutation(n)
        rnd.append(lr_eval(X[pm[:a]], y[pm[:a]], X[pm[b:]], y[pm[b:]], C, thr)[0]["auc"])
    res["random_split_distribution"] = {"repeats": len(rnd), "auc_mean": float(np.mean(rnd)),
                                        "auc_std": float(np.std(rnd, ddof=1)), "auc_min": float(np.min(rnd)),
                                        "auc_max": float(np.max(rnd))}

    emb = {}
    for e in cfg["embargo_sensitivity"]:
        ix, rep = chronological_split(df, market, SplitConfig(**{**scfg.to_dict(), "embargo": e}))
        m = lr_eval(X[ix["train"]], y[ix["train"]], X[ix["test"]], y[ix["test"]], C, thr)[0]
        emb[str(e)] = {"test_auc": m["auc"], "n_train": len(ix["train"]), "n_test": len(ix["test"]),
                       "removed": {p: r["purged_outcome_overlap"] + r["embargoed"] for p, r in rep["partitions"].items()}}
    res["embargo_sensitivity"] = emb

    # expanding-window walk-forward (replaces the original undated 5-fold KFold)
    wf = []
    d_idx, end_idx = df["d_idx"].to_numpy(), df["end_idx"].to_numpy()
    for yr in cfg["walk_forward_test_years"]:
        lo = market.index_of(f"{yr}-01-01")
        hi = int(market.dates.searchsorted(pd.Timestamp(f"{yr}-12-31"), side="right")) - 1
        trn = np.flatnonzero(end_idx < lo)
        tst = np.flatnonzero((d_idx >= lo + scfg.embargo) & (d_idx <= hi))
        m = lr_eval(X[trn], y[trn], X[tst], y[tst], C, thr)[0]
        wf.append({"test_year": yr, "n_train": len(trn), "n_test": len(tst), "auc": m["auc"], "accuracy": m["accuracy"],
                   "positive_rate": m["positive_rate"]})
    aucs = np.array([w["auc"] for w in wf])
    res["walk_forward"] = {"folds": wf, "auc_mean": float(aucs.mean()), "auc_std": float(aucs.std())}

    # ---------------- comparator models (same chronological split) ----------------
    Ztr, Zva, Zte = sc.transform(X[tr]), sc.transform(X[va]), sc.transform(X[te])
    seed = cfg["comparators_seed"]
    comps = {"LR C=1 (primary)": (m_val["auc"], m_test["auc"], m_test["accuracy"])}
    for name, Cc in [("LR C=0.1", 0.1), ("LR C=10", 10.0)]:
        th_c = fit_exact(Ztr, y[tr].astype(float), lam_for(Cc, len(tr)))
        comps[name] = (roc_auc_score(y[va], predict_proba(th_c, Zva)), roc_auc_score(y[te], predict_proba(th_c, Zte)),
                       float(((predict_proba(th_c, Zte) >= thr) == y[te]).mean()))
    scores_te = {"LR": p_te}
    for name, mdl in [("RF", RandomForestClassifier(n_estimators=200, max_depth=8, random_state=seed, n_jobs=4)),
                      ("GB", GradientBoostingClassifier(n_estimators=200, max_depth=3, random_state=seed)),
                      ("SVM-RBF", CalibratedClassifierCV(SVC(C=1.0, kernel="rbf"), cv=3))]:
        mdl.fit(Ztr, y[tr])
        pv, pt = mdl.predict_proba(Zva)[:, 1], mdl.predict_proba(Zte)[:, 1]
        comps[name] = (roc_auc_score(y[va], pv), roc_auc_score(y[te], pt), float(((pt >= 0.5) == y[te]).mean()))
        scores_te[name] = pt
    res["models"] = {k: {"val_auc": float(v[0]), "test_auc": float(v[1]), "test_acc": float(v[2])} for k, v in comps.items()}

    # ---------------- rule-oracle degeneracy on the dated rows ----------------
    y_rule = heuristic_label(X)
    mr_val, _, sc_r, th_r = lr_eval(X[tr], y_rule[tr], X[va], y_rule[va], C, thr)
    mr_test = classification_metrics(y_rule[te], predict_proba(th_r, sc_r.transform(X[te])), thr)
    d_i = FEATURES.index("days_since_last_rebalance")
    res["rule_oracle"] = {
        "rule_label_positive_rate": float(y_rule.mean()),
        "rule_label_val_auc": mr_val["auc"], "rule_label_test_auc": mr_test["auc"],
        "outcome_label_test_auc": m_test["auc"],
        "degeneracy_gap": mr_test["auc"] - m_test["auc"],
        "agreement_rule_vs_outcome": float((y_rule == y).mean()),
        "corr_days_rule_label": float(np.corrcoef(X[:, d_i], y_rule)[0, 1]),
        "corr_days_outcome_label": float(np.corrcoef(X[:, d_i], y)[0, 1]),
    }

    # ---------------- deterministic baselines on the test partition ----------------
    def hard(pred):
        mm = classification_metrics(y[te], pred.astype(float), 0.5)
        return {k: mm[k] for k in ("auc", "accuracy", "precision", "recall", "f1", "mcc", "balanced_accuracy")}
    maj = int(round(y[tr].mean()))
    res["baselines"] = {
        "B0_majority": {"accuracy": float((y[te] == maj).mean()), "majority_class": maj},
        "B1_calendar_90d": hard(rule_calendar(X[te])),
        "B2_band_drift_0.20_wmax_0.35": hard(rule_band(X[te])),
        "B3_legacy_heuristic": hard(y_rule[te]),
    }

    # ---------------- feature diagnostics ----------------
    res["feature_stats"] = [{"name": f, "train_mean": float(X[tr, i].mean()), "train_std": float(X[tr, i].std()),
                             "test_mean": float(X[te, i].mean()), "test_std": float(X[te, i].std()),
                             "corr_label_train": float(np.corrcoef(X[tr, i], y[tr])[0, 1]),
                             "coef": float(th[i])} for i, f in enumerate(FEATURES)]

    dump(res, HERE / "results.json")
    dump(split_report, HERE / "split_report.json")
    dump({"config_file": str(cfg_path), "config": cfg, "generator_config": gcfg.to_dict(),
          "environment": environment(), "runtime_s": time.time() - t_start}, HERE / "run_meta.json")

    tables = HERE / "tables"
    tables.mkdir(exist_ok=True)
    pd.DataFrame([{"protocol": k, **{m: v[m] for m in ("n", "auc", "accuracy", "f1", "mcc", "brier", "ece")}}
                  for k, v in protocols.items()]).to_csv(tables / "protocols.csv", index=False)
    pd.DataFrame([{"model": k, **v} for k, v in res["models"].items()]).to_csv(tables / "models.csv", index=False)
    pd.DataFrame(wf).to_csv(tables / "walk_forward.csv", index=False)
    pd.DataFrame([{"partition": p, **r} for p, r in split_report["partitions"].items()]).to_csv(tables / "split.csv", index=False)

    print(json.dumps({"primary_test": {k: round(v, 4) for k, v in m_test.items() if isinstance(v, float)},
                      "protocols_auc": {k: round(v["auc"], 4) for k, v in protocols.items()},
                      "walk_forward": [round(res["walk_forward"]["auc_mean"], 4), round(res["walk_forward"]["auc_std"], 4)],
                      "models": {k: round(v["test_auc"], 4) for k, v in res["models"].items()},
                      "rule_oracle_gap": round(res["rule_oracle"]["degeneracy_gap"], 4),
                      "split": {p: r["kept"] for p, r in split_report["partitions"].items()}}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESEARCH / "configs" / "phase1_temporal.json")
