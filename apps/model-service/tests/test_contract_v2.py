"""Contract v2: training-only scaler, dated corpus, and version enforcement."""

import unittest

import numpy as np
import pandas as pd

from app.main import DATASET_PATH, FEATURE_COLS, FEATURE_SPEC, MODEL_CONTRACT, SCALER_MEAN, SCALER_STD, validate_contract


class ScalerProvenanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df = pd.read_csv(DATASET_PATH)

    def test_scaler_is_fitted_on_the_training_partition_only(self) -> None:
        train = self.df[self.df["split"] == "train"][FEATURE_COLS].to_numpy(dtype=float)
        np.testing.assert_allclose(SCALER_MEAN, train.mean(axis=0), rtol=0, atol=1e-12)
        np.testing.assert_allclose(SCALER_STD, train.std(axis=0, ddof=0), rtol=1e-12, atol=0)

    def test_scaler_is_not_the_full_corpus_scaler(self) -> None:
        full = self.df[FEATURE_COLS].to_numpy(dtype=float)
        self.assertGreater(np.abs(full.mean(axis=0) - SCALER_MEAN).max(), 1e-6)

    def test_partitions_are_chronological_and_outcome_windows_do_not_cross(self) -> None:
        df = self.df
        tr, va, te = (df[df["split"] == s] for s in ("train", "validation", "test"))
        self.assertLess(tr["label_end_date"].max(), va["decision_date"].min())
        self.assertLess(va["label_end_date"].max(), te["decision_date"].min())
        self.assertLessEqual(tr["decision_date"].max(), "2019-12-31")
        self.assertGreaterEqual(te["decision_date"].min(), "2023-01-01")

    def test_versions_are_v2(self) -> None:
        self.assertEqual(MODEL_CONTRACT, {"feature_version": 1, "scaler_version": 2, "model_version": 2})
        self.assertEqual(FEATURE_SPEC["labelVersion"], 2)


class ContractValidationTest(unittest.TestCase):
    def test_current_contract_is_accepted(self) -> None:
        validate_contract(dict(MODEL_CONTRACT))

    def test_any_stale_or_missing_version_is_rejected(self) -> None:
        for key in MODEL_CONTRACT:
            for bad in (None, MODEL_CONTRACT[key] - 1, MODEL_CONTRACT[key] + 1, float(MODEL_CONTRACT[key]) + 0.5, True, "2"):
                body = dict(MODEL_CONTRACT)
                if bad is None:
                    body.pop(key)
                else:
                    body[key] = bad
                with self.assertRaises(ValueError, msg=f"{key}={bad!r}"):
                    validate_contract(body)

    def test_legacy_v1_triple_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_contract({"feature_version": 1, "scaler_version": 1, "model_version": 1})



class SeedEndpointTest(unittest.TestCase):
    """POST /train/dataset trains on the chronological train partition and
    reproduces the research pipeline's primary test AUC (Phase 1)."""

    def test_seed_reproduces_research_primary_result(self) -> None:
        import asyncio
        import json
        from pathlib import Path
        from unittest import mock

        import app.main as main

        class _Req:
            headers = {"x-model-service-secret": "s"}

        with mock.patch.object(main, "MODEL_SERVICE_SECRET", "s"), mock.patch.object(main, "DEMO_MODEL_ENABLED", True):
            out = asyncio.run(main.train_from_dataset(_Req()))
        self.assertEqual(out["n_samples"], out["evaluation"]["train_samples"])
        self.assertEqual(out["scaler_version"], 2)
        research = Path(__file__).resolve().parents[3] / "research" / "experiments" / "phase1_temporal" / "results.json"
        if research.exists():
            expected = json.loads(research.read_text())["primary"]["test"]["auc"]
            self.assertAlmostEqual(out["evaluation"]["test_auc"], expected, places=4)


if __name__ == "__main__":
    unittest.main()
