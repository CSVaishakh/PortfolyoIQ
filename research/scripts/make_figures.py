"""Paper figures for Phases 1-4, generated only from saved experiment outputs.

Usage: research/.venv/bin/python research/scripts/make_figures.py [phase1|phase2|phase3|phase4|all]
Output: research/figures/*.pdf (+ .png previews)

Palette: five categorical hues validated with the dataviz validator (light surface,
all checks PASS incl. >=3:1 contrast); series also differ by line style/marker so
identity never relies on colour alone. A neutral grey is reserved for references.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

R = Path(__file__).resolve().parents[1]
EXP = R / "experiments"
FIG = R / "figures"
PAL = ["#257de0", "#e8730c", "#2a9d8f", "#8a5cd6", "#c94c4c"]
REF = "#555555"
STYLES = ["-", "--", "-.", ":", (0, (5, 1, 1, 1))]
MARK = ["o", "s", "^", "D", "v"]

plt.rcParams.update({
    "font.family": "serif", "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8,
    "legend.fontsize": 7, "xtick.labelsize": 7, "ytick.labelsize": 7, "lines.linewidth": 1.4,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e6e6e6",
    "grid.linewidth": 0.6, "axes.edgecolor": "#999999", "figure.dpi": 150, "savefig.bbox": "tight",
})


def save(fig, name):
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / f"{name}.pdf")
    fig.savefig(FIG / f"{name}.png", dpi=200)
    plt.close(fig)
    print("wrote", name)


# ─────────────────────────────── Phase 1 ───────────────────────────────
def phase1():
    r = json.loads((EXP / "phase1_temporal" / "results.json").read_text())
    # protocol comparison with random-split distribution band
    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    rows = [("Row order, legacy scaler\n(v1 protocol on v2 data)", r["protocols"]["row_order_60_20_20_legacy_scaler"]["auc"]),
            ("Chronological,\nno purge / embargo", r["protocols"]["chronological_no_purge_no_embargo"]["auc"]),
            ("Chronological, purged +\nembargo, train scaler", r["primary"]["test"]["auc"])]
    rd = r["random_split_distribution"]
    y = np.arange(len(rows))[::-1]
    ax.axvspan(rd["auc_mean"] - 2 * rd["auc_std"], rd["auc_mean"] + 2 * rd["auc_std"], color="#dfe9f7", lw=0)
    ax.axvline(rd["auc_mean"], color=PAL[0], lw=1, ls="--")
    ax.text(rd["auc_mean"], len(rows) - 0.35, "random splits\nmean ± 2 s.d. (20 seeds)", ha="center", va="bottom", fontsize=6, color="#333333")
    ci = r["primary"]["test_auc_block_bootstrap_by_date"]["auc_ci95"]
    for yi, (lab, v) in zip(y, rows):
        ax.plot([v], [yi], "o", color=PAL[1] if yi else PAL[4], ms=5)
        ax.text(v + 0.0015, yi, f"{v:.4f}", va="center", fontsize=6.5)
    ax.errorbar([rows[-1][1]], [y[-1]], xerr=[[rows[-1][1] - ci[0]], [ci[1] - rows[-1][1]]], color=PAL[4], capsize=2, lw=1)
    ax.set_yticks(y, [l for l, _ in rows])
    ax.set_xlabel("Test ROC-AUC (logistic regression, dataset v2)")
    ax.set_xlim(0.615, 0.672)
    ax.set_ylim(-0.6, len(rows) + 0.3)
    save(fig, "p1_protocols")

    wf = pd.DataFrame(r["walk_forward"]["folds"])
    fig, ax = plt.subplots(figsize=(3.4, 1.8))
    ax.plot(wf["test_year"], wf["auc"], marker="o", color=PAL[0], ms=4)
    ax.axhline(r["walk_forward"]["auc_mean"], color=REF, lw=0.9, ls="--")
    ax.text(wf["test_year"].iloc[0], r["walk_forward"]["auc_mean"] + 0.003, f"mean {r['walk_forward']['auc_mean']:.4f}", fontsize=6.5, color="#333333")
    ax.set_xlabel("Walk-forward test year (expanding window, purged)")
    ax.set_ylabel("ROC-AUC")
    save(fig, "p1_walk_forward")


# ─────────────────────────────── Phase 2 ───────────────────────────────
def _rounds(prefix):
    d = EXP / "phase2_federated" / "rounds"
    frames = [pd.read_csv(f) for f in sorted(d.glob(f"{prefix}_s*.csv"))]
    return pd.concat(frames).groupby("round").mean(numeric_only=True).reset_index()


def phase2():
    s = json.loads((EXP / "phase2_federated" / "summary.json").read_text())
    central = s["centralized_reference"]["auc"]
    parts = [("iid", "IID"), ("profile", "Non-IID (profiles)"), ("dirichlet_1.0", "Dirichlet α=1"),
             ("dirichlet_0.5", "Dirichlet α=0.5"), ("dirichlet_0.1", "Dirichlet α=0.1")]
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.2))
    for i, (p, lab) in enumerate(parts):
        g = _rounds(f"{p}_fedavg_main")
        axes[0].semilogy(g["round"], np.maximum(g["objective_gap"], 1e-7), color=PAL[i], ls=STYLES[i], label=lab)
        axes[1].plot(g["round"], g["test_auc"], color=PAL[i], ls=STYLES[i], label=lab)
    axes[0].axhline(1e-3, color=REF, lw=0.8, ls=":")
    axes[0].text(200, 1.15e-3, "tolerance 10⁻³", ha="right", fontsize=6.5, color="#333333")
    axes[0].set_xlabel("Communication round")
    axes[0].set_ylabel("Objective gap J(θ) − J(θ*)")
    axes[1].axhline(central, color=REF, lw=0.9, ls="--")
    axes[1].text(200, central + 0.001, f"centralized {central:.4f}", ha="right", fontsize=6.5, color="#333333")
    axes[1].set_xlabel("Communication round")
    axes[1].set_ylabel("Global test ROC-AUC")
    axes[1].set_ylim(0.57, 0.632)
    axes[1].legend(frameon=False, ncol=1, loc="lower right")
    fig.suptitle("FedAvg convergence (mean of 3 seeds; E=1, full participation)", fontsize=8)
    save(fig, "p2_convergence")

    fig, ax = plt.subplots(figsize=(3.5, 2.3))
    meth = [("centralized", "Centralized"), ("fedavg", "FedAvg"), ("local", "Local only (mean of clients)")]
    x = np.arange(len(parts))
    for j, (m, lab) in enumerate(meth):
        mu = [s["main"][f"{p}/{m}"]["auc"]["mean"] for p, _ in parts]
        sd = [s["main"][f"{p}/{m}"]["auc"]["std"] for p, _ in parts]
        ax.errorbar(x + (j - 1) * 0.18, mu, yerr=sd, fmt=MARK[j], color=[REF, PAL[0], PAL[1]][j], ms=4.5,
                    capsize=1.5, lw=0.9, label=lab)
    ax.set_xticks(x, [l.replace(" (profiles)", "\n(profiles)").replace("Dirichlet ", "Dir. ") for _, l in parts], fontsize=6.5)
    ax.set_ylabel("Global test ROC-AUC")
    ax.set_xlabel("← more IID        client partition        more heterogeneous →", fontsize=6.5)
    ax.legend(frameon=False, fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, 1.22), ncol=3)
    save(fig, "p2_comparison")

    fig, axes = plt.subplots(1, 3, figsize=(7.0, 1.9))
    for k, (key, lab) in enumerate([("participation", "Participation rate"), ("local_epochs", "Local epochs E"), ("clip_l2", "Clip norm L")]):
        for i, (p, plab) in enumerate([("iid", "IID"), ("profile", "Non-IID (profiles)")]):
            vals = sorted({float(kk.split("=")[1]) for kk in s["sweeps"] if kk.startswith(f"{p}/{key}=")})
            r2t = [s["sweeps"][f"{p}/{key}={v:g}" if f"{p}/{key}={v:g}" in s["sweeps"] else f"{p}/{key}={v}"]["rounds_to_gap_tol"]["mean"] for v in vals]
            axes[k].plot(range(len(vals)), r2t, marker=MARK[i], color=PAL[i], ls=STYLES[i], label=plab, ms=4)
            axes[k].set_xticks(range(len(vals)), [f"{v:g}" for v in vals])
        axes[k].set_xlabel(lab)
    axes[0].set_ylabel("Rounds to gap ≤ 10⁻³")
    axes[0].legend(frameon=False)
    save(fig, "p2_sweeps")

    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    ref = _rounds("profile_fedavg_main")
    ax.plot(ref["round"], ref["test_auc"], color=REF, ls="-", label="No attacker (L=5)")
    for i, (L, lab) in enumerate([("1e+09", "Attacker, no clipping"), ("5", "Attacker, L=5 (platform)"), ("0.25", "Attacker, L=0.25")]):
        g = _rounds(f"attack_clip_{L}")
        ax.plot(g["round"], g["test_auc"], color=PAL[i + 1], ls=STYLES[i + 1], label=lab)
    ax.set_xlabel("Communication round")
    ax.set_ylabel("Global test ROC-AUC")
    ax.legend(frameon=False, fontsize=6.5, loc="lower right")
    save(fig, "p2_attack")


# ─────────────────────────────── Phase 3 ───────────────────────────────
def phase3():
    sens = pd.read_csv(EXP / "phase3_simulation" / "tables" / "sensitivity.csv")
    fig, axes = plt.subplots(2, 2, figsize=(7.0, 3.8), sharex=True)
    for col, mode in enumerate(["factor", "constituent"]):
        d = sens[sens["mode"] == mode]
        for i, c in enumerate(sorted(d["cost"].unique())):
            e = d[d["cost"] == c].sort_values("risk_aversion")
            axes[0, col].plot(e["risk_aversion"], e["positive_rate_test"], marker=MARK[i], ms=3.5, color=PAL[i], ls=STYLES[i], label=f"c = {c * 1e4:.0f} bps")
            axes[1, col].plot(e["risk_aversion"], e["test_auc"], marker=MARK[i], ms=3.5, color=PAL[i], ls=STYLES[i])
        axes[0, col].set_title(f"{mode.capitalize()} mode")
        axes[1, col].set_xlabel("Risk aversion A")
    axes[0, 0].set_ylabel("Test positive rate")
    axes[1, 0].set_ylabel("LR test ROC-AUC")
    axes[0, 0].legend(frameon=False, fontsize=6.5)
    save(fig, "p3_sensitivity")


# ─────────────────────────────── Phase 4 ───────────────────────────────
NAMES4 = [("A_buy_and_hold", "A Buy & hold"), ("B_calendar_90", "B Calendar 90 sessions"),
          ("C_drift_band", "C Drift band (paper rule)"), ("C2_target_band", "C\u2032 Target band 0.20"),
          ("D_constituent", "D ML detector (validated threshold)")]
SHORT4 = ["A", "B", "C", "C\u2032", "D"]


def phase4():
    c = json.loads((EXP / "phase4_backtesting" / "curves.json").read_text())
    res = json.loads((EXP / "phase4_backtesting" / "results.json").read_text())
    dates = pd.to_datetime(c["dates"])
    base = np.array(c["equity"]["A_buy_and_hold"])
    fig, axes = plt.subplots(4, 1, figsize=(7.0, 6.4), sharex=True, gridspec_kw={"height_ratios": [1.6, 1.2, 1, 1]})
    for i, (n, lab) in enumerate(NAMES4):
        eq = np.array(c["equity"][n])
        axes[0].plot(dates, eq, color=PAL[i], ls=STYLES[i], label=lab)
        axes[1].plot(dates, (eq / base - 1) * 100, color=PAL[i], ls=STYLES[i])
        axes[2].plot(dates, np.array(c["drawdown"][n]) * 100, color=PAL[i], ls=STYLES[i])
        rs = c["rolling_sharpe"][n]
        axes[3].plot(dates[len(dates) - len(rs):], rs, color=PAL[i], ls=STYLES[i])
    axes[0].set_ylabel("Equity, average of\n300 portfolios (start=1)")
    axes[1].set_ylabel("Equity relative to\nbuy & hold (%)")
    axes[2].set_ylabel("Drawdown (%)")
    axes[3].set_ylabel("Rolling 126-session\nSharpe (rf=0)")
    axes[0].legend(frameon=False, ncol=2, fontsize=6.5, loc="lower right")
    axes[1].axhline(0, color=REF, lw=0.7)
    axes[3].axhline(0, color=REF, lw=0.7)
    save(fig, "p4_equity_drawdown_sharpe")

    pp = c["per_portfolio"]
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.2))
    for k, (key, lab) in enumerate([("n_rebalances", "Rebalancing events"), ("turnover", "Two-sided turnover (\u00d7)"),
                                    ("costs", "Transaction costs\n(per unit initial value)")]):
        data = [[p[n][key] for p in pp] for n, _ in NAMES4]
        bp = axes[k].boxplot(data, patch_artist=True, widths=0.6, showfliers=False,
                             medianprops={"color": "#191919", "lw": 1})
        for patch, col in zip(bp["boxes"], PAL):
            patch.set_facecolor(col)
            patch.set_alpha(0.75)
            patch.set_edgecolor("white")
        axes[k].scatter(range(1, 6), [np.mean(d) for d in data], marker="D", s=12, color="#191919", zorder=3,
                        label="mean" if k == 0 else None)
        axes[k].set_xticks(range(1, 6), SHORT4)
        axes[k].set_yscale("symlog", linthresh={"n_rebalances": 1, "turnover": 0.1, "costs": 0.001}[key])
        axes[k].set_ylim(bottom=0)
        axes[k].set_title(lab)
    axes[0].legend(frameon=False, fontsize=6, loc="upper left")
    save(fig, "p4_turnover_costs")

    sens = pd.DataFrame(res["sensitivity"])
    sc = sens[sens["risk_aversion"] == 45.0].sort_values("cost")
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    for i, (n, lab) in enumerate(NAMES4):
        ax.plot(sc["cost"] * 1e4, sc[f"{n}|sharpe"], marker=MARK[i], ms=4, color=PAL[i], ls=STYLES[i], label=SHORT4[i])
    ax.set_xlabel("Transaction cost c (bps of traded value)")
    ax.set_ylabel("Mean Sharpe, test (rf=6%)")
    ax.legend(frameon=False, fontsize=6, ncol=5, loc="lower left")
    save(fig, "p4_cost_sensitivity")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    for name, fn in (("phase1", phase1), ("phase2", phase2), ("phase3", phase3), ("phase4", phase4)):
        if which in (name, "all"):
            fn()
