"""Phase 2 — federated learning experiments.

Usage:  research/.venv/bin/python research/experiments/phase2_federated/run.py [config]

Pipeline
  1. Generate each client's local data with its own portfolio profile (factor mode,
     dated). The union of client data is the centralized dataset.
  2. One chronological split (purged, embargoed) over the union; each client keeps
     its rows in each partition. Global test set = union of client test rows.
  3. Scaler from aggregated client moments (== pooled train scaler).
  4. For every partition (IID re-deal, natural profile non-IID, Dirichlet alpha):
     centralized LR (reference), independent local LR, FedAvg; 3 seeds.
  5. Sweeps over participation, local epochs, clipping; attack and contract demos.

Writes research/experiments/phase2_federated/{runs.csv, summary.json,
heterogeneity.json, rounds/<run>.csv, run_meta.json, tables/*.csv}.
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

from pfiq import FEATURES, RESEARCH  # noqa: E402
from pfiq.federated import (FedConfig, build_clients, federated_scaler, heterogeneity,  # noqa: E402
                            partition_dirichlet, partition_iid, rounds_to_tolerance, run_fedavg)
from pfiq.generator import GeneratorConfig, generate  # noqa: E402
from pfiq.lr import fit_exact, lam_for, objective, predict_proba  # noqa: E402
from pfiq.market import load_market  # noqa: E402
from pfiq.metrics import classification_metrics  # noqa: E402
from pfiq.runlog import dump, environment, load_config, sha256_file  # noqa: E402
from pfiq.splits import SplitConfig, assert_no_leakage, chronological_split  # noqa: E402

METRICS = ("auc", "accuracy", "precision", "recall", "f1", "mcc", "brier", "ece")


def make_data(cfg, market):
    frames = []
    for k, c in enumerate(cfg["clients"]):
        g = GeneratorConfig(**cfg["generator_defaults"], n_samples=cfg["samples_per_client"],
                            seed=cfg["data_seed_base"] + k, basket_shares=c["basket_shares"],
                            selection_tilt=c["selection_tilt"], elapsed_range=tuple(c["elapsed_range"]),
                            client=c["name"])
        frames.append(generate(g, market).assign(client_id=k))
    df = pd.concat(frames, ignore_index=True)
    df["sample_id"] = np.arange(len(df))
    return df


def partition(name, df, sizes, seed, cfg):
    rng = np.random.default_rng(10_000 + seed)
    K = len(sizes)
    if name == "profile":
        return [np.flatnonzero(df["client_id"].to_numpy() == k) for k in range(K)]
    if name == "iid":
        return partition_iid(sizes, len(df), rng)
    if name.startswith("dirichlet_"):
        alpha = float(name.split("_")[1])
        groups = df[cfg["dirichlet_group_by"]].astype(str).agg("|".join, axis=1).to_numpy()
        return partition_dirichlet(groups, K, alpha, rng)
    raise ValueError(name)


def main(cfg_path: Path) -> None:
    t_all = time.time()
    cfg = load_config(cfg_path)
    market = load_market()
    df = make_data(cfg, market)
    data_path = RESEARCH / "data" / "derived" / "dataset_phase2_clients.csv.gz"
    df.to_csv(data_path, index=False)
    df = pd.read_csv(data_path)
    X = df[FEATURES].to_numpy()
    y = df["rebalancing_label"].to_numpy()
    scfg = SplitConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in cfg["split"].items()})
    idx, split_rep = chronological_split(df, market, scfg)
    assert_no_leakage(df, idx)
    split_of = np.full(len(df), "excluded", dtype=object)
    for p, ix in idx.items():
        split_of[ix] = p
    names = [c["name"] for c in cfg["clients"]]
    sizes = [int((df["client_id"] == k).sum()) for k in range(len(names))]
    C = cfg["C"]

    # ---- centralized reference: identical for every partition (same pooled rows) ----
    pooled = build_clients([np.arange(len(df))], split_of, X, y, ["pooled"])[0]
    sc = federated_scaler([pooled])
    Z = {p: sc.transform(pooled.X[p]) for p in ("train", "validation", "test")}
    yv = pooled.y
    lam = lam_for(C, len(yv["train"]))
    t0 = time.time()
    th_star = fit_exact(Z["train"], yv["train"], lam)
    central_secs = time.time() - t0
    J_star = objective(th_star, Z["train"], yv["train"], lam)
    central = classification_metrics(yv["test"], predict_proba(th_star, Z["test"]))
    central["train_seconds"] = central_secs

    rows, het_all = [], {}
    (HERE / "rounds").mkdir(exist_ok=True)

    def record(run_id, partition_name, method, seed, metrics, extra=None):
        rows.append({"run_id": run_id, "partition": partition_name, "method": method, "seed": seed,
                     **{m: metrics.get(m) for m in METRICS}, **(extra or {})})

    def fed_run(run_id, part_name, seed, clients, fcfg):
        theta, log, comm = run_fedavg(clients, sc, fcfg, Z_eval=Z, y_eval=yv, theta_star=th_star, J_star=J_star)
        pd.DataFrame(log).to_csv(HERE / "rounds" / f"{run_id}.csv", index=False)
        m = classification_metrics(yv["test"], predict_proba(theta, Z["test"]))
        snap = {f"test_auc_r{r}": next((e["test_auc"] for e in log if e["round"] == r), None) for r in cfg["report_rounds"]}
        per_client = [classification_metrics(c.y["test"], predict_proba(theta, sc.transform(c.X["test"])))["auc"]
                      for c in clients if c.n("test") and len(set(c.y["test"])) == 2]
        extra = {**fcfg.to_dict(), **comm, **snap, "final_objective_gap": log[-1]["objective_gap"],
                 "final_param_distance": log[-1]["param_distance"],
                 "rounds_to_gap_tol": rounds_to_tolerance(log, "objective_gap", cfg["convergence_tolerance"]),
                 "client_test_auc_mean": float(np.mean(per_client)), "client_test_auc_std": float(np.std(per_client)),
                 "rounds_activated": int(sum(e["activated"] for e in log)),
                 "updates_clipped": int(sum(e["clipped"] for e in log)),
                 "updates_rejected_contract": int(sum(e["rejected_contract"] for e in log))}
        for k in ("participation", "local_epochs", "clip_l2", "rounds", "lr", "lr_decay", "batch_size", "seed"):
            extra[k] = getattr(fcfg, k)
        record(run_id, part_name, "fedavg", seed, m, extra)
        return theta, log

    main_fed = cfg["fedavg_main"]
    for part_name in cfg["partitions"]:
        for seed in cfg["seeds"]:
            parts = partition(part_name, df, sizes, seed, cfg)
            clients = build_clients(parts, split_of, X, y, names)
            # federated scaler must equal the pooled one (it is computed from client moments)
            np.testing.assert_allclose(federated_scaler(clients).mean, sc.mean, atol=1e-9)
            if seed == cfg["seeds"][0] or part_name == "iid":
                het_all[f"{part_name}/seed{seed}"] = heterogeneity(clients, sc, th_star, lam, C)
            record(f"{part_name}_central_s{seed}", part_name, "centralized", seed, central,
                   {"train_seconds": central_secs, "json_bytes_up": 0, "json_bytes_down": 0})
            # independent local training: each client alone, its own sklearn-equivalent lam
            loc_g, loc_own, secs = [], [], 0.0
            for c in clients:
                t1 = time.time()
                th_k = fit_exact(sc.transform(c.X["train"]), c.y["train"], lam_for(C, c.n()))
                secs += time.time() - t1
                loc_g.append(classification_metrics(yv["test"], predict_proba(th_k, Z["test"])))
                if c.n("test") and len(set(c.y["test"])) == 2:
                    loc_own.append(classification_metrics(c.y["test"], predict_proba(th_k, sc.transform(c.X["test"])))["auc"])
            mean_g = {m: float(np.mean([x[m] for x in loc_g])) for m in METRICS}
            record(f"{part_name}_local_s{seed}", part_name, "local", seed, mean_g,
                   {"local_global_auc_std_across_clients": float(np.std([x["auc"] for x in loc_g])),
                    "local_global_auc_min": float(np.min([x["auc"] for x in loc_g])),
                    "local_global_auc_max": float(np.max([x["auc"] for x in loc_g])),
                    "client_test_auc_mean": float(np.mean(loc_own)), "client_test_auc_std": float(np.std(loc_own)),
                    "train_seconds": secs, "json_bytes_up": 0, "json_bytes_down": 0})
            fed_run(f"{part_name}_fedavg_main_s{seed}", part_name, seed, clients, FedConfig(**main_fed, C=C, seed=seed))
            print(f"[{time.time() - t_all:6.0f}s] {part_name} seed {seed} done", flush=True)

    # ---- sweeps (one factor at a time around the main configuration) ----
    sw = cfg["sweeps"]
    for part_name in sw["partitions"]:
        for seed in cfg["seeds"]:
            clients = build_clients(partition(part_name, df, sizes, seed, cfg), split_of, X, y, names)
            for key in ("participation", "local_epochs", "clip_l2"):
                for v in sw[key]:
                    if v == main_fed[key]:
                        continue  # identical to the main run
                    fc = FedConfig(**{**main_fed, key: v}, C=C, seed=seed)
                    fed_run(f"{part_name}_sweep_{key}_{v}_s{seed}", part_name, seed, clients, fc)
            print(f"[{time.time() - t_all:6.0f}s] sweeps {part_name} seed {seed} done", flush=True)

    # ---- robustness: one malicious client, with and without clipping ----
    at = cfg["attack"]
    for seed in cfg["seeds"]:
        clients = build_clients(partition(at["partition"], df, sizes, seed, cfg), split_of, X, y, names)
        for L in at["clip_l2"]:
            fc = FedConfig(**{**main_fed, "clip_l2": L}, C=C, seed=seed,
                           malicious={"client": at["malicious_client"], "scale": at["scale"]})
            fed_run(f"attack_clip_{L:g}_s{seed}", at["partition"], seed, clients, fc)

    # ---- contract gating demonstration ----
    cd = cfg["contract_demo"]
    clients = build_clients(partition(cd["partition"], df, sizes, 1, cfg), split_of, X, y, names)
    fed_run("contract_demo_stale_client", cd["partition"], 1, clients,
            FedConfig(**{**main_fed, "rounds": cd["rounds"]}, C=C, seed=1, stale_contract_clients=cd["stale_contract_clients"]))

    runs = pd.DataFrame(rows)
    runs.to_csv(HERE / "runs.csv", index=False)

    # ---- aggregate: mean +- sd over seeds ----
    def agg(sel):
        out = {}
        for m in list(METRICS) + ["final_objective_gap", "rounds_to_gap_tol", "json_bytes_up", "json_bytes_down",
                                  "train_seconds", "client_test_auc_mean"]:
            if m in sel and sel[m].notna().any():
                v = pd.to_numeric(sel[m], errors="coerce")
                out[m] = {"mean": float(v.mean()), "std": float(v.std(ddof=1)) if v.notna().sum() > 1 else 0.0,
                          "n": int(v.notna().sum())}
        return out
    summary = {"centralized_reference": central, "main": {}, "sweeps": {}, "attack": {}}
    for part_name in cfg["partitions"]:
        for method in ("centralized", "local", "fedavg"):
            sel = runs[(runs.partition == part_name) & (runs.method == method)
                       & ~runs.run_id.str.contains("sweep|attack|contract")]
            summary["main"][f"{part_name}/{method}"] = agg(sel)
    for part_name in sw["partitions"]:
        for key in ("participation", "local_epochs", "clip_l2"):
            for v in sw[key]:
                tag = f"{part_name}_fedavg_main" if v == main_fed[key] else f"{part_name}_sweep_{key}_{v}_"
                sel = runs[runs.run_id.str.startswith(tag)]
                summary["sweeps"][f"{part_name}/{key}={v}"] = agg(sel)
    for L in at["clip_l2"]:
        summary["attack"][f"clip={L:g}"] = agg(runs[runs.run_id.str.startswith(f"attack_clip_{L:g}_")])
    summary["contract_demo"] = runs[runs.run_id == "contract_demo_stale_client"].iloc[0][
        ["updates_rejected_contract", "rounds_activated", "auc"]].to_dict()

    dump(summary, HERE / "summary.json")
    dump(het_all, HERE / "heterogeneity.json")
    dump(split_rep, HERE / "split_report.json")
    dump({"config_file": str(cfg_path), "config": cfg, "dataset_sha256": sha256_file(data_path),
          "client_sizes": dict(zip(names, sizes)), "environment": environment(),
          "runtime_s": time.time() - t_all}, HERE / "run_meta.json")
    print(json.dumps({k: {m: round(v[m]["mean"], 4) for m in ("auc", "mcc") if m in v}
                      for k, v in summary["main"].items()}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESEARCH / "configs" / "phase2_federated.json")
