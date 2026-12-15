"""Federated simulation of the PortfolioIQ aggregation protocol.

Mirrors apps/platform-service/src/federated.ts (clip-then-sample-weighted-mean,
MIN_PARTICIPANTS = 2, contract-triple validation, activation only after every
check passes) and adds the parts the product does not yet have: a consistent
local optimiser, client sampling, round-level telemetry and byte accounting.

Objective (see lr.py): every client minimises
    F_k(theta) = mean local logloss + (lam/2)||w||^2,   lam = 1/(C * n_train_total)
so that sum_k (n_k/n) F_k = J, the centralized objective. FedAvg therefore
targets the same optimum as centralized training; what differs is optimisation
error under partial participation, local drift and non-IID data.

Only parameters, sample counts, contract versions and scalar validation losses
cross the client boundary in this simulation. Raw rows never leave a Client.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict

import numpy as np
from sklearn.metrics import roc_auc_score

from . import SPEC_PATH
from .lr import Scaler, fit_exact, gradient, lam_for, objective, predict_proba, sgd_local

_SPEC = json.loads(SPEC_PATH.read_text())
CONTRACT = {"feature_version": _SPEC["featureVersion"], "scaler_version": _SPEC["scalerVersion"],
            "model_version": _SPEC["modelVersion"]}
MIN_PARTICIPANTS = 2


# ───────────────────────────── clients and partitions ─────────────────────────────
@dataclass
class Client:
    cid: int
    name: str
    X: dict            # partition -> raw features (n_p, d)
    y: dict            # partition -> labels
    contract: dict = field(default_factory=lambda: dict(CONTRACT))

    def n(self, part="train") -> int:
        return len(self.y[part])

    # sufficient statistics for the federated scaler (count, sum, sum of squares)
    def moments(self):
        X = self.X["train"]
        return len(X), X.sum(0), (X ** 2).sum(0)


def build_clients(rows_by_client: list[np.ndarray], split_of: np.ndarray, X: np.ndarray, y: np.ndarray,
                  names: list[str]) -> list[Client]:
    out = []
    for k, rows in enumerate(rows_by_client):
        Xd, yd = {}, {}
        for p in ("train", "validation", "test"):
            r = rows[split_of[rows] == p]
            Xd[p], yd[p] = X[r], y[r].astype(float)
        out.append(Client(k, names[k], Xd, yd))
    return out


def partition_iid(sizes: list[int], n_rows: int, rng) -> list[np.ndarray]:
    """Uniform random re-deal of the pooled rows with the given client sizes."""
    perm = rng.permutation(n_rows)
    cuts = np.cumsum(sizes)[:-1]
    return [np.sort(p) for p in np.split(perm, cuts)]


def partition_dirichlet(groups: np.ndarray, n_clients: int, alpha: float, rng, min_rows: int = 50,
                        max_tries: int = 100) -> list[np.ndarray]:
    """For every group g (e.g. basket x label), split its rows across clients with
    proportions ~ Dir(alpha * 1). Small alpha -> each group concentrates on few
    clients (strong feature and label skew); large alpha -> IID."""
    uniq = np.unique(groups)
    for _ in range(max_tries):
        parts = [[] for _ in range(n_clients)]
        for g in uniq:
            rows = rng.permutation(np.flatnonzero(groups == g))
            p = rng.dirichlet(np.full(n_clients, alpha))
            cuts = (np.cumsum(p)[:-1] * len(rows)).astype(int)
            for k, chunk in enumerate(np.split(rows, cuts)):
                parts[k].extend(chunk.tolist())
        if min(len(p) for p in parts) >= min_rows:
            return [np.sort(np.array(p, dtype=int)) for p in parts]
    raise RuntimeError("Dirichlet partition could not satisfy min_rows")


def federated_scaler(clients: list[Client]) -> Scaler:
    n, s1, s2 = 0, 0.0, 0.0
    for c in clients:
        a, b, q = c.moments()
        n, s1, s2 = n + a, s1 + b, s2 + q
    return Scaler.from_moments(n, s1, s2)


def heterogeneity(clients: list[Client], sc: Scaler, theta_star: np.ndarray, lam: float, C: float) -> dict:
    """Label/feature skew and objective dissimilarity at the centralized optimum.
    G^2 = sum_k (n_k/n) ||grad F_k(theta*)||^2 (zero iff every client is already
    stationary at theta*, i.e. no client drift)."""
    n = sum(c.n() for c in clients)
    Zs = [sc.transform(c.X["train"]) for c in clients]
    pooled_pos = sum(c.y["train"].sum() for c in clients) / n
    pooled_mean = sum(Z.sum(0) for Z in Zs) / n
    per = []
    g2 = 0.0
    for c, Z in zip(clients, Zs):
        g = gradient(theta_star, Z, c.y["train"], lam)
        g2 += c.n() / n * float(g @ g)
        th_k = fit_exact(Z, c.y["train"], lam_for(C, c.n()))
        per.append({"client": c.name, "n_train": c.n(), "n_validation": c.n("validation"), "n_test": c.n("test"),
                    "positive_rate_train": float(c.y["train"].mean()),
                    "positive_rate_test": float(c.y["test"].mean()) if c.n("test") else None,
                    "feature_mean_shift_l2": float(np.linalg.norm(Z.mean(0) - pooled_mean)),
                    "grad_norm_at_theta_star": float(np.linalg.norm(g)),
                    "local_optimum_distance": float(np.linalg.norm(th_k - theta_star))})
    tv = sum(c.n() / n * abs(c.y["train"].mean() - pooled_pos) for c in clients)
    return {"clients": per, "gradient_dissimilarity_G2": g2,
            "label_skew_weighted_abs_dev": float(tv),
            "mean_feature_shift_l2": float(np.mean([p["feature_mean_shift_l2"] for p in per])),
            "mean_local_optimum_distance": float(np.mean([p["local_optimum_distance"] for p in per]))}


# ──────────────────────────────── FedAvg ─────────────────────────────────
@dataclass
class FedConfig:
    rounds: int = 100
    participation: float = 1.0       # fraction of clients sampled per round
    local_epochs: int = 1
    batch_size: int = 64
    lr: float = 0.05
    lr_decay: float = 0.0            # lr_r = lr / (1 + lr_decay * r)
    clip_l2: float = 5.0             # MAX_UPDATE_L2_NORM in the platform
    C: float = 1.0
    eval_every: int = 1
    activation_max_val_loss_increase: float | None = None   # None = gate disabled (logged only)
    stale_contract_clients: list = field(default_factory=list)
    malicious: dict | None = None    # {"client": k, "scale": s}: sends theta_g + s * delta_k
    seed: int = 0

    def to_dict(self):
        return asdict(self)


def _payload_bytes(theta: np.ndarray, n: int | None, contract: dict) -> tuple[int, int]:
    """(JSON bytes as the platform API would carry it, raw float64 bytes)."""
    body = {"coef": [theta[:-1].tolist()], "intercept": [float(theta[-1])], **contract}
    if n is not None:
        body["n_samples"] = int(n)
    return len(json.dumps(body).encode()), theta.size * 8 + (8 if n is not None else 0) + 3 * 4


def clip(delta: np.ndarray, L: float) -> tuple[np.ndarray, bool]:
    nrm = float(np.linalg.norm(delta))
    if nrm <= L:
        return delta, False
    return delta * (L / nrm), True


def run_fedavg(clients: list[Client], sc: Scaler, cfg: FedConfig, *, Z_eval: dict, y_eval: dict,
               theta_star: np.ndarray, J_star: float) -> tuple[np.ndarray, list[dict], dict]:
    """Z_eval/y_eval: pooled standardized train/validation/test used ONLY for
    telemetry (objective gap, AUC); they never influence training."""
    rng = np.random.default_rng(cfg.seed)
    n_total = sum(c.n() for c in clients)
    lam = lam_for(cfg.C, n_total)
    Z = {c.cid: {p: sc.transform(c.X[p]) for p in ("train", "validation")} for c in clients}
    theta = np.zeros(Z_eval["train"].shape[1] + 1)
    K = len(clients)
    m = max(MIN_PARTICIPANTS, int(round(cfg.participation * K)))
    log, bytes_up, bytes_down, raw_up, raw_down = [], 0, 0, 0, 0
    prev_val_loss = None
    t0 = time.time()
    for r in range(1, cfg.rounds + 1):
        lr = cfg.lr / (1.0 + cfg.lr_decay * (r - 1))
        chosen = np.sort(rng.choice(K, size=m, replace=False))
        updates, weights, n_clipped, norms, rejected = [], [], 0, [], 0
        for k in chosen:
            c = clients[k]
            jb, rb = _payload_bytes(theta, None, CONTRACT)
            bytes_down += jb
            raw_down += rb
            if k in cfg.stale_contract_clients:
                contract = {**CONTRACT, "scaler_version": CONTRACT["scaler_version"] - 1}
            else:
                contract = c.contract
            th_k, _ = sgd_local(theta, Z[k]["train"], c.y["train"], lam, epochs=cfg.local_epochs,
                                batch_size=cfg.batch_size, lr=lr, rng=rng)
            delta = th_k - theta
            if cfg.malicious and cfg.malicious["client"] == k:
                delta = cfg.malicious["scale"] * delta
            jb, rb = _payload_bytes(theta + delta, c.n(), contract)
            bytes_up += jb
            raw_up += rb
            # server-side validation (as isValidWeightRow)
            if contract != CONTRACT or not np.isfinite(delta).all() or c.n() <= 0:
                rejected += 1
                continue
            norms.append(float(np.linalg.norm(delta)))
            d_c, was = clip(delta, cfg.clip_l2)
            n_clipped += int(was)
            updates.append(d_c)
            weights.append(c.n())
        entry = {"round": r, "lr": lr, "selected": int(m), "accepted": len(updates), "rejected_contract": rejected,
                 "clipped": n_clipped, "mean_update_norm": float(np.mean(norms)) if norms else 0.0}
        activated = False
        if len(updates) >= MIN_PARTICIPANTS:
            w = np.array(weights, dtype=float)
            cand = theta + (w[:, None] * np.array(updates)).sum(0) / w.sum()
            ok = np.isfinite(cand).all()
            # federated validation: clients report local validation loss; server averages by n
            nv = np.array([clients[k].n("validation") for k in chosen], dtype=float)
            if ok and nv.sum() > 0:
                losses = np.array([objective(cand, Z[k]["validation"], clients[k].y["validation"], 0.0)
                                   if clients[k].n("validation") else 0.0 for k in chosen])
                val_loss = float((nv * losses).sum() / nv.sum())
                entry["fed_val_loss"] = val_loss
                if (cfg.activation_max_val_loss_increase is not None and prev_val_loss is not None
                        and val_loss > prev_val_loss * (1 + cfg.activation_max_val_loss_increase)):
                    ok = False
                    entry["gate_rejected"] = True
            if ok:
                theta = cand          # atomic activation: only after every check passed
                activated = True
                prev_val_loss = entry.get("fed_val_loss", prev_val_loss)
        entry["activated"] = activated
        if r % cfg.eval_every == 0 or r == cfg.rounds:
            entry["objective_gap"] = objective(theta, Z_eval["train"], y_eval["train"], lam) - J_star
            entry["param_distance"] = float(np.linalg.norm(theta - theta_star))
            entry["val_auc"] = float(roc_auc_score(y_eval["validation"], predict_proba(theta, Z_eval["validation"])))
            entry["test_auc"] = float(roc_auc_score(y_eval["test"], predict_proba(theta, Z_eval["test"])))
        entry["bytes_up_cum"], entry["bytes_down_cum"] = bytes_up, bytes_down
        log.append(entry)
    comm = {"json_bytes_up": bytes_up, "json_bytes_down": bytes_down, "raw_bytes_up": raw_up,
            "raw_bytes_down": raw_down, "train_seconds": time.time() - t0}
    return theta, log, comm


def rounds_to_tolerance(log: list[dict], key: str, tol: float) -> int | None:
    for e in log:
        if key in e and e[key] <= tol:
            return e["round"]
    return None
