"""Generate every numeric table and in-text number of the revised paper from the
experiment outputs. Nothing numeric in paper/*.tex is typed by hand:
tables live in tables/, in-text numbers are macros in numbers.tex.

Usage: research/.venv/bin/python paper/scripts/make_tables.py
"""

from __future__ import annotations

import json
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1]          # paper/
HERE = PAPER                                          # numbers.tex is written here
EXP = PAPER.parent / "research" / "experiments"
OUT = PAPER / "tables"


def load(p):
    return json.loads((EXP / p).read_text())


B0 = load("phase0_baseline/results.json")
P1 = load("phase1_temporal/results.json")
P2 = load("phase2_federated/summary.json")
H2 = load("phase2_federated/heterogeneity.json")
P3 = load("phase3_simulation/results.json")
P4 = load("phase4_backtesting/results.json")

f3 = lambda x: f"{x:.3f}"
f4 = lambda x: f"{x:.4f}"
pct = lambda x, d=2: f"{100 * x:.{d}f}"
sgn = lambda x, d=3: f"{x:+.{d}f}".replace("-", "$-$")
ci = lambda c, d=3: f"[{c[0]:.{d}f}, {c[1]:.{d}f}]".replace("-", "$-$")


def table(name, body):
    (OUT / f"{name}.tex").write_text(body.strip() + "\n")


macros = {}


def m(name, val):
    macros[name] = val


# ───────────────────────── numbers used in the prose ─────────────────────────
pt = P1["primary"]["test"]
m("OldAUC", f4(B0["primary"]["test"]["auc"]))
m("OldECE", f4(B0["primary"]["test"]["ece"]))
m("OldGap", f4(B0["matched_control"]["test_auc"] - B0["primary"]["test"]["auc"]))
m("OldRuleAUC", f4(B0["matched_control"]["test_auc"]))
m("OldRF", f4(B0["models"]["RF"]["test_auc"]))
m("NewAUC", f4(pt["auc"]))
m("NewAUCci", ci(P1["primary"]["test_auc_block_bootstrap_by_date"]["auc_ci95"], 4))
m("NewVal", f4(P1["primary"]["validation"]["auc"]))
m("NewECE", f4(pt["ece"]))
m("NewMCC", f4(pt["mcc"]))
m("NewBrier", f4(pt["brier"]))
m("NewF", f4(pt["f1"]))
m("NewPos", f4(P1["dataset"]["positive_rate"]))
m("NewDates", f"{P1['dataset']['distinct_decision_dates']:,}".replace(",", "{,}"))
m("RowOrderAUC", f4(P1["protocols"]["row_order_60_20_20_train_scaler"]["auc"]))
m("RandMean", f4(P1["random_split_distribution"]["auc_mean"]))
m("RandSd", f4(P1["random_split_distribution"]["auc_std"]))
m("WFMean", f4(P1["walk_forward"]["auc_mean"]))
m("WFSd", f4(P1["walk_forward"]["auc_std"]))
m("WFMin", f4(min(f["auc"] for f in P1["walk_forward"]["folds"])))
m("WFMax", f4(max(f["auc"] for f in P1["walk_forward"]["folds"])))
m("NewRuleAUC", f4(P1["rule_oracle"]["rule_label_test_auc"]))
m("NewGap", f4(P1["rule_oracle"]["degeneracy_gap"]))
m("NewRF", f4(P1["models"]["RF"]["test_auc"]))
m("NewCalAUC", f4(P1["baselines"]["B1_calendar_90d"]["auc"]))
m("NewBandAUC", f4(P1["baselines"]["B2_band_drift_0.20_wmax_0.35"]["auc"]))
m("NewHeurAUC", f4(P1["baselines"]["B3_legacy_heuristic"]["auc"]))
emb = P1["embargo_sensitivity"]
m("EmbZero", f4(emb["0"]["test_auc"]))
m("EmbFortyTwo", f4(emb["42"]["test_auc"]))
m("PurgedTrain", str(emb["10"]["removed"]["train"]))
m("PurgedVal", str(emb["10"]["removed"]["validation"]))
m("EmbTest", str(emb["10"]["removed"]["test"]))
SP = load("phase1_temporal/split_report.json")["partitions"]
m("PurgeTrain", str(SP["train"]["purged_outcome_overlap"]))
m("PurgeVal", str(SP["validation"]["purged_outcome_overlap"]))
m("EmbVal", str(SP["validation"]["embargoed"]))
m("EmbTestRows", str(SP["test"]["embargoed"]))

mn = P2["main"]
m("FedCentral", f4(P2["centralized_reference"]["auc"]))
m("FedIID", f4(mn["iid/fedavg"]["auc"]["mean"]))
m("FedProfile", f4(mn["profile/fedavg"]["auc"]["mean"]))
m("LocalProfile", f4(mn["profile/local"]["auc"]["mean"]))
m("FedDirLow", f4(mn["dirichlet_0.1/fedavg"]["auc"]["mean"]))
m("FedDirLowSd", f4(mn["dirichlet_0.1/fedavg"]["auc"]["std"]))
m("LocalDirLow", f4(mn["dirichlet_0.1/local"]["auc"]["mean"]))
m("FedRounds", f"{mn['iid/fedavg']['rounds_to_gap_tol']['mean']:.0f}")
m("FedMBup", f"{mn['iid/fedavg']['json_bytes_up']['mean'] / 1e6:.2f}")
att = P2["attack"]
m("AttNoClip", f4(att["clip=1e+09"]["auc"]["mean"]))
m("AttClipFive", f4(att["clip=5"]["auc"]["mean"]))
m("AttClipSmall", f4(att["clip=0.25"]["auc"]["mean"]))
m("StaleRejected", f"{P2['contract_demo']['updates_rejected_contract']:.0f}")

c3, fa = P3["modes"]["constituent"], P3["modes"]["factor"]
m("ConAUC", f4(c3["test"]["auc"]))
m("ConAUCci", ci(c3["test_auc_block_bootstrap_by_date"]["auc_ci95"], 4))
m("ConVal", f4(c3["validation"]["auc"]))
m("ConECE", f4(c3["test"]["ece"]))
m("ConPos", f4(c3["positive_rate"]))
m("CrossECE", f4(P3["cross_mode"]["factor_model_on_constituent_test"]["ece"]))
m("CrossAUC", f4(P3["cross_mode"]["factor_model_on_constituent_test"]["auc"]))
sens3 = {(r["mode"], r["risk_aversion"], r["cost"]): r for r in P3["sensitivity"]}
m("ConAzero", f4(sens3[("constituent", 0.0, 0.0035)]["test_auc"]))
m("FacAzero", f4(sens3[("factor", 0.0, 0.0035)]["test_auc"]))
m("ConAhundred", f4(sens3[("constituent", 100.0, 0.0035)]["test_auc"]))
m("Members", f"{P3['universe']['symbols_with_prices']}")
m("MinEligible", f"{P3['universe']['eligible_members_per_session']['min']}")

ts = P4["test_summary"]
th = P4["threshold_selection"]
m("ThrCon", f"{th['D_constituent']['selected']:.2f}")
m("ThrFac", f"{th['D_factor']['selected']:.2f}")
for key, tag in [("A_buy_and_hold", "A"), ("B_calendar_90", "B"), ("C_drift_band", "C"),
                 ("C2_target_band", "Cp"), ("D_constituent", "D"), ("D_factor", "Df"),
                 ("D_constituent_p0.50_unselected", "Dhalf")]:
    m(f"Sharpe{tag}", f3(ts[key]["sharpe"]["mean"]))
    m(f"Reb{tag}", f"{ts[key]['n_rebalances']['mean']:.1f}")
    m(f"Cost{tag}", pct(ts[key]["total_costs_per_unit_initial"]["mean"], 2))
pc = P4["paired_cross_portfolio"]
tb = P4["time_block_bootstrap"]
m("DASharpe", sgn(pc["D_constituent-A_buy_and_hold"]["sharpe"]["mean_diff"]))
m("DBSharpe", sgn(pc["D_constituent-B_calendar_90"]["sharpe"]["mean_diff"]))
m("DBSharpeCI", ci(pc["D_constituent-B_calendar_90"]["sharpe"]["ci95"]))
m("DCpCAGR", sgn(100 * pc["D_constituent-C2_target_band"]["cagr"]["mean_diff"], 2))
m("DBtime", sgn(100 * tb["D_constituent-B_calendar_90"]["annualized_diff"], 2))
m("DBtimeCI", ci([100 * x for x in tb["D_constituent-B_calendar_90"]["ci95_annualized"]], 2))
m("DAtimeCI", ci([100 * x for x in tb["D_constituent-A_buy_and_hold"]["ci95_annualized"]], 2))
m("CostRatio", f"{100 * ts['D_constituent']['total_costs_per_unit_initial']['mean'] / ts['B_calendar_90']['total_costs_per_unit_initial']['mean']:.0f}")


# ───────────────────────── R1: original vs revised ─────────────────────────
r = [
    ("Corpus", "v1, undated", "v2 factor, dated", "v3 constituent, dated"),
    ("Split", "row order 60/20/20", "chrono.\\ + purge + embargo", "chrono.\\ + purge + embargo"),
    ("Scaler", "legacy 5k rows", "train partition", "train partition"),
    ("Positive rate", f4(B0["dataset"]["positive_rate"]), f4(P1["dataset"]["positive_rate"]), f4(c3["positive_rate"])),
    ("Validation AUC", f4(B0["primary"]["val_auc"]), f4(P1["primary"]["validation"]["auc"]), f4(c3["validation"]["auc"])),
    ("\\textbf{Test AUC}", f"\\textbf{{{f4(B0['primary']['test']['auc'])}}}", f"\\textbf{{{f4(pt['auc'])}}}", f"\\textbf{{{f4(c3['test']['auc'])}}}"),
    ("Test AUC 95\\% CI", ci(B0["bootstrap"]["auc_ci95"], 4) + "$^a$",
     ci(P1["primary"]["test_auc_block_bootstrap_by_date"]["auc_ci95"], 4) + "$^b$",
     ci(c3["test_auc_block_bootstrap_by_date"]["auc_ci95"], 4) + "$^b$"),
    ("Test MCC", f4(B0["primary"]["test"]["mcc"]), f4(pt["mcc"]), f4(c3["test"]["mcc"])),
    ("Test Brier", f4(B0["primary"]["test"]["brier"]), f4(pt["brier"]), f4(c3["test"]["brier"])),
    ("Test ECE", f4(B0["primary"]["test"]["ece"]), f4(pt["ece"]), f4(c3["test"]["ece"])),
    ("Rule-label test AUC", f4(B0["matched_control"]["test_auc"]), f4(P1["rule_oracle"]["rule_label_test_auc"]), f4(c3["rule_label_test_auc"])),
    ("Degeneracy gap", f4(B0["matched_control"]["test_auc"] - B0["primary"]["test"]["auc"]), f4(P1["rule_oracle"]["degeneracy_gap"]), f4(c3["degeneracy_gap"])),
    ("Random forest test AUC", f4(B0["models"]["RF"]["test_auc"]), f4(P1["models"]["RF"]["test_auc"]), "---"),
]
body = "\n".join(" & ".join(row) + " \\\\" for row in r)
table("r1_old_vs_new", rf"""
\begin{{table*}}[t]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{8pt}}
\begin{{tabular}}{{@{{}}lccc@{{}}}}
\toprule
& \textbf{{Original}} (paper) & \textbf{{Revised}}, Phase 1 & \textbf{{Revised}}, Phase 3 \\
\midrule
{body}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Original against revised evaluation of the same detector (LR, $C{{=}}1$,
12 features, label \eqref{{eq:e23}}). The original column is reproduced
bit-for-bit from the original pipeline; the revised columns are new
measurements, not corrections of the old numbers.}}
\label{{tab:r1}}
\vspace{{0.5mm}}
\raggedright\scriptsize
$^a$ i.i.d.\ row bootstrap. $^b$ block bootstrap over decision dates (500 resamples).
\end{{table*}}
""")

# ───────────────────────── R2: evaluation protocols ─────────────────────────
pr = P1["protocols"]
rows = [
    ("Row order 60/20/20 (original protocol)", pr["row_order_60_20_20_train_scaler"]["auc"]),
    ("Random shuffle 60/20/20", pr["random_shuffle_60_20_20"]["auc"]),
    (f"Random shuffle, 20 seeds (mean $\\pm$ s.d.)", None),
    ("Chronological, no purge, no embargo", pr["chronological_no_purge_no_embargo"]["auc"]),
    ("\\textbf{Chronological + purge + 10-session embargo}", pt["auc"]),
    ("\\quad embargo 0 / 21 / 42 sessions", None),
    (f"Walk-forward, {len(P1['walk_forward']['folds'])} yearly folds (mean $\\pm$ s.d.)", None),
]
lines = []
for name, v in rows:
    if v is not None:
        lines.append(f"{name} & {f4(v)} \\\\")
    elif "20 seeds" in name:
        lines.append(f"{name} & {f4(P1['random_split_distribution']['auc_mean'])} $\\pm$ {f4(P1['random_split_distribution']['auc_std'])} \\\\")
    elif "embargo 0" in name:
        lines.append(f"{name} & {f4(emb['0']['test_auc'])} / {f4(emb['21']['test_auc'])} / {f4(emb['42']['test_auc'])} \\\\")
    else:
        lines.append(f"{name} & {f4(P1['walk_forward']['auc_mean'])} $\\pm$ {f4(P1['walk_forward']['auc_std'])} \\\\")
yr = " ".join(f"{y}: {f3(v)}" for y, v in P1["primary"]["test_auc_by_year"].items()) if isinstance(P1["primary"].get("test_auc_by_year"), dict) else ""
table("r2_protocols", rf"""
\begin{{table}}[tb]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{3pt}}
\begin{{tabular}}{{@{{}}lr@{{}}}}
\toprule
Protocol (dataset v2, LR $C{{=}}1$) & Test ROC-AUC \\
\midrule
{chr(10).join(lines)}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Evaluation protocol comparison on the dated corpus. Only the protocol changes.}}
\label{{tab:r2}}
\end{{table}}
""")

# ───────────────────────── R3: federated ─────────────────────────
part = [("iid", "IID"), ("profile", "Profiles"), ("dirichlet_10.0", "Dir($\\alpha{=}10$)"),
        ("dirichlet_1.0", "Dir($\\alpha{=}1$)"), ("dirichlet_0.5", "Dir($\\alpha{=}0.5$)"),
        ("dirichlet_0.1", "Dir($\\alpha{=}0.1$)")]
g2 = {k.split("/")[0]: v["gradient_dissimilarity_G2"] for k, v in H2.items() if k.endswith("seed1")}
lines = []
for k, lab in part:
    f, l = mn[f"{k}/fedavg"], mn[f"{k}/local"]
    lines.append(f"{lab} & {g2[k]:.4f} & {f4(f['auc']['mean'])} $\\pm$ {f['auc']['std']:.4f} & "
                 f"{f4(l['auc']['mean'])} $\\pm$ {l['auc']['std']:.4f} & {f4(f['mcc']['mean'])} & {f4(f['ece']['mean'])} \\\\")
table("r3_federated", rf"""
\begin{{table}}[tb]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{2.5pt}}
\begin{{tabular}}{{@{{}}lrccrr@{{}}}}
\toprule
Partition & $G^2$ & FedAvg AUC & Local-only AUC & MCC & ECE \\
\midrule
{chr(10).join(lines)}
\midrule
Centralized & --- & {f4(P2['centralized_reference']['auc'])} & --- & {f4(P2['centralized_reference']['mcc'])} & {f4(P2['centralized_reference']['ece'])} \\
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Federated evaluation, 5 clients, 200 rounds, $q{{=}}1$, $E{{=}}1$, $L{{=}}5$,
mean $\pm$ s.d.\ over 3 seeds, on the pooled 2023--26 test set. Local-only:
mean test AUC of the five clients' own models. $G^2$: gradient dissimilarity
at the centralized optimum (seed 1).}}
\label{{tab:r3}}
\end{{table}}
""")

# ───────────────────────── R4: sensitivity (phase 3) ─────────────────────────
lines = []
for A in [0.0, 10.0, 25.0, 45.0, 75.0, 100.0]:
    fr, cr = sens3[("factor", A, 0.0035)], sens3[("constituent", A, 0.0035)]
    lines.append(f"{A:.0f} & {f3(fr['positive_rate_test'])} & {f3(fr['test_auc'])} & {f3(cr['positive_rate_test'])} & {f3(cr['test_auc'])} \\\\")
table("r4_sensitivity", rf"""
\begin{{table}}[tb]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{4pt}}
\begin{{tabular}}{{@{{}}rcccc@{{}}}}
\toprule
& \multicolumn{{2}}{{c}}{{Factor (simulated returns)}} & \multicolumn{{2}}{{c}}{{Constituent (real returns)}} \\
\cmidrule(lr){{2-3}}\cmidrule(lr){{4-5}}
$A$ & test pos.\ rate & test AUC & test pos.\ rate & test AUC \\
\midrule
{chr(10).join(lines)}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Label and detector sensitivity to risk aversion $A$ at $c{{=}}35$\,bps
(model retrained per setting). With real returns and $A{{=}}0$ the task is near chance.}}
\label{{tab:r4}}
\end{{table}}
""")

# ───────────────────────── R5: backtest summary ─────────────────────────
names = [("A_buy_and_hold", "A Buy \\& hold"), ("B_calendar_90", "B Calendar 90"),
         ("C_drift_band", "C Drift band"), ("C2_target_band", "C$'$ Target band"),
         ("D_factor", f"D factor ($\\theta{{=}}{th['D_factor']['selected']:.2f}$)"),
         ("D_constituent", f"\\textbf{{D constituent}} ($\\theta{{=}}{th['D_constituent']['selected']:.2f}$)"),
         ("D_constituent_p0.50_unselected", "D constituent, $\\theta{=}0.50^\\dagger$")]
lines = []
for k, lab in names:
    s = ts[k]
    lines.append(" & ".join([lab, pct(s["cagr"]["mean"]), pct(s["annualized_volatility"]["mean"]),
                             f3(s["sharpe"]["mean"]), f3(s["sortino"]["mean"]),
                             pct(s["max_drawdown"]["mean"], 1).replace("-", "$-$"), f3(s["calmar"]["mean"]),
                             f"{s['n_rebalances']['mean']:.1f}", f"{s['turnover_two_sided']['mean']:.2f}",
                             pct(s["total_costs_per_unit_initial"]["mean"], 2), f"{s['final_value']['mean']:.4f}"]) + " \\\\")
table("r5_backtest", rf"""
\begin{{table*}}[t]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{4pt}}
\begin{{tabular}}{{@{{}}lrrrrrrrrrr@{{}}}}
\toprule
Strategy & CAGR \% & Vol.\ \% & Sharpe & Sortino & MDD \% & Calmar & Rebal. & Turnover & Costs \% & Final value \\
\midrule
{chr(10).join(lines)}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Test backtest, 2023-01-02 to 2026-07-31 (882 sessions), 300 portfolios of
point-in-time NIFTY~50 members, real adjusted closes, next-session execution,
$c{{=}}35$\,bps, $r_f{{=}}6\%$. Means across portfolios. Thresholds were selected
on a separate 2020--22 validation backtest and frozen.
$^\dagger$Not selected; shown to isolate the effect of thresholding.}}
\label{{tab:r5}}
\end{{table*}}
""")

# ───────────────────────── R6: paired comparisons ─────────────────────────
lines = []
for x, lab in [("A_buy_and_hold", "A"), ("B_calendar_90", "B"), ("C_drift_band", "C"), ("C2_target_band", "C$'$")]:
    p = pc[f"D_constituent-{x}"]
    t = tb[f"D_constituent-{x}"]
    lines.append(f"D $-$ {lab} & {sgn(p['sharpe']['mean_diff'])} {ci(p['sharpe']['ci95'])} & "
                 f"{sgn(100 * t['annualized_diff'], 2)} {ci([100 * v for v in t['ci95_annualized']], 2)} \\\\")
table("r6_paired", rf"""
\begin{{table}}[tb]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{3pt}}
\begin{{tabular}}{{@{{}}lcc@{{}}}}
\toprule
& $\Delta$Sharpe, cross-portfolio & $\Delta$ann.\ return (pp), time-block \\
\midrule
{chr(10).join(lines)}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Paired differences for D (constituent model) on the test backtest, with 95\% CIs.
Cross-portfolio: bootstrap of per-portfolio differences (shared market path,
so it understates path risk). Time-block: circular block bootstrap
(21-session blocks) of the average portfolio's daily return difference.}}
\label{{tab:r6}}
\end{{table}}
""")

# ───────────────────────── R7: evaluation shortcuts (reframed paper) ─────────────────────────
ro = P1["rule_oracle"]
m("Agree", f4(ro["agreement_rule_vs_outcome"]))
m("CorrDaysRule", f4(ro["corr_days_rule_label"]))
m("CorrDaysOut", f4(ro["corr_days_outcome_label"]))
m("ConRuleAUC", f4(c3["rule_label_test_auc"]))
m("ConGap", f4(c3["degeneracy_gap"]))
dh, dc = ts["D_constituent_p0.50_unselected"], ts["D_constituent"]
rows7 = [
    ("Heuristic labels instead of outcome labels", "test AUC",
     f4(ro["rule_label_test_auc"]), f4(pt["auc"]), sgn(ro["degeneracy_gap"], 4)),
    ("Row-order split instead of chronological", "test AUC",
     f4(P1["protocols"]["row_order_60_20_20_train_scaler"]["auc"]), f4(pt["auc"]),
     sgn(P1["protocols"]["row_order_60_20_20_train_scaler"]["auc"] - pt["auc"], 4)),
    ("Random split (20 seeds) instead of chronological", "test AUC",
     f4(P1["random_split_distribution"]["auc_mean"]), f4(pt["auc"]),
     sgn(P1["random_split_distribution"]["auc_mean"] - pt["auc"], 4)),
    ("Simulated returns instead of real ($A{=}0$)", "test AUC",
     f4(sens3[("factor", 0.0, 0.0035)]["test_auc"]), f4(sens3[("constituent", 0.0, 0.0035)]["test_auc"]),
     sgn(sens3[("factor", 0.0, 0.0035)]["test_auc"] - sens3[("constituent", 0.0, 0.0035)]["test_auc"], 4)),
    ("Simulator-trained model served on real data", "test ECE",
     f4(P3["cross_mode"]["factor_model_on_constituent_test"]["ece"]), f4(c3["test"]["ece"]),
     sgn(P3["cross_mode"]["factor_model_on_constituent_test"]["ece"] - c3["test"]["ece"], 4)),
    ("Default threshold 0.5 instead of validated", "rebalances",
     f"{dh['n_rebalances']['mean']:.0f}", f"{dc['n_rebalances']['mean']:.1f}", "---"),
    ("\\quad same comparison", "Sharpe",
     f4(dh["sharpe"]["mean"]), f4(dc["sharpe"]["mean"]), sgn(dh["sharpe"]["mean"] - dc["sharpe"]["mean"], 4)),
    ("Equal-weight drift band (as specified)", "rebalances",
     f"{ts['C_drift_band']['n_rebalances']['mean']:.0f}", f"{ts['C2_target_band']['n_rebalances']['mean']:.1f}", "---"),
]
lines = [" & ".join(r) + " \\\\" for r in rows7]
table("r7_shortcuts", rf"""
\begin{{table*}}[t]
\centering
\scriptsize
\setlength{{\tabcolsep}}{{5pt}}
\begin{{tabular}}{{@{{}}llrrr@{{}}}}
\toprule
Evaluation shortcut & Metric & With shortcut & Honest protocol & Distortion \\
\midrule
{chr(10).join(lines)}
\bottomrule
\end{{tabular}}
\vspace{{1mm}}
\caption{{Measured effect of common evaluation shortcuts, each varied alone on the
same detector. Honest protocol: outcome labels, chronological split with purge and
embargo, real point-in-time prices, threshold selected on validation. The last
row compares the original band rule with a target-relative band (C$'$).}}
\label{{tab:r7}}
\end{{table*}}
""")

(HERE / "numbers.tex").write_text(
    "% Generated by make_tables.py from research/experiments/*; do not edit.\n"
    + "\n".join(f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()) + "\n")

print("wrote", sorted(p.name for p in OUT.glob("r*.tex")), "and numbers.tex with", len(macros), "macros")
