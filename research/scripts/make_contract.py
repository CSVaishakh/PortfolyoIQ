"""Publish model contract v2 from the Phase 1 run.

  packages/model-contract/feature-spec.json      scaler fitted on the TRAIN partition only
  packages/model-contract/parity-fixtures.json   regenerated cross-runtime fixture
  apps/model-service/dataset-v2.csv              canonical dated corpus with its split column

Feature formulas are unchanged (featureVersion stays 1); the scaler changes
(scalerVersion 2) and the model/label lineage changes (modelVersion 2,
labelVersion 2). Every stored v1 weight row becomes contract-incompatible and is
refused (HTTP 409) — intended.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pfiq import FEATURES, PARITY_PATH, REPO, RESEARCH, SPEC_PATH  # noqa: E402
from pfiq.lr import Scaler  # noqa: E402
from pfiq.market import load_market  # noqa: E402
from pfiq.runlog import sha256_file  # noqa: E402
from pfiq.splits import SplitConfig, chronological_split  # noqa: E402

P1 = RESEARCH / "experiments" / "phase1_temporal"
DATASET_OUT = REPO / "apps" / "model-service" / "dataset-v2.csv"
VERSIONS = {"featureVersion": 1, "scalerVersion": 2, "modelVersion": 2, "labelVersion": 2}


def main() -> None:
    res = json.loads((P1 / "results.json").read_text())
    meta = json.loads((P1 / "run_meta.json").read_text())
    df = pd.read_csv(RESEARCH / meta["config"]["dataset_out"])
    market = load_market()
    scfg = SplitConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in meta["config"]["split"].items()})
    idx, _ = chronological_split(df, market, scfg)

    split = np.full(len(df), "excluded", dtype=object)
    for p, ix in idx.items():
        split[ix] = p
    X_train = df.loc[idx["train"], FEATURES].to_numpy()
    sc = Scaler.fit(X_train)
    np.testing.assert_allclose(sc.mean, res["primary"]["scaler_mean"], rtol=0, atol=1e-12)

    out = df[["decision_date", "label_end_date"] + FEATURES + ["rebalancing_label"]].copy()
    out.insert(2, "split", split)
    out.to_csv(DATASET_OUT, index=False)
    # the spec must describe the CSV exactly as the model service will read it
    X_csv = pd.read_csv(DATASET_OUT).query("split == 'train'")[FEATURES].to_numpy()
    sc = Scaler.fit(X_csv)

    spec = {
        **VERSIONS,
        "featureNames": FEATURES,
        "scalerMean": [float(v) for v in sc.mean],
        "scalerStd": [float(v) for v in sc.std],
        "provenance": {
            "dataset": "apps/model-service/dataset-v2.csv",
            "datasetSha256": sha256_file(DATASET_OUT),
            "generator": "research/pfiq/generator.py (mode=factor, seed=%d)" % meta["generator_config"]["seed"],
            "scalerFit": "population mean/std over the 'train' partition only (n=%d)" % len(X_csv),
            "split": scfg.to_dict(),
            "label": "y = 1{dCE > 0}, dCE = (t-w)'f + A[Var(w)-Var(t)] - c||t-w||_1, A=%s, c=%s, H=%d"
                     % (meta["generator_config"]["risk_aversion"], meta["generator_config"]["cost"],
                        meta["generator_config"]["horizon"]),
            "producedBy": "research/scripts/make_contract.py",
            "supersedes": "scalerVersion 1 (fitted on the legacy 5,000-row heuristic corpus)",
        },
    }
    SPEC_PATH.write_text(json.dumps(spec, indent=2) + "\n")

    mu, sd = sc.mean, sc.std
    test_rows = df.loc[idx["test"], FEATURES].to_numpy()
    raw = np.vstack([mu, mu + sd, mu - 2 * sd, test_rows[0], test_rows[len(test_rows) // 2]])
    Z = np.where(sd < 1e-9, 0.0, (raw - mu) / sd)
    coef = np.array(res["primary"]["coef"], dtype=float)
    b = float(res["primary"]["intercept"])
    logit = Z @ coef + b
    prob = 1.0 / (1.0 + np.exp(-logit))
    fixtures = {
        "description": ("Cross-runtime parity fixture. The TypeScript client and the Python model service must both "
                        "reproduce these standardized vectors, logits, and probabilities from the same "
                        "feature-spec.json constants. Regenerate with research/scripts/make_contract.py."),
        "featureVersion": VERSIONS["featureVersion"],
        "scalerVersion": VERSIONS["scalerVersion"],
        "modelVersion": VERSIONS["modelVersion"],
        "rawVectors": raw.tolist(),
        "standardizedVectors": Z.tolist(),
        "canonicalCoeff": [coef.tolist()],
        "canonicalIntercept": [b],
        "expectedLogits": logit.tolist(),
        "expectedProbabilities": prob.tolist(),
        "nFeatures": len(FEATURES),
    }
    PARITY_PATH.write_text(json.dumps(fixtures, indent=2) + "\n")
    counts = pd.Series(split).value_counts().to_dict()
    print(f"spec v{VERSIONS} written; dataset {DATASET_OUT.name} rows by split {counts}")


if __name__ == "__main__":
    main()
