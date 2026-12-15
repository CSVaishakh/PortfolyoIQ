import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { contractPayload, hasCurrentModelContract, MODEL_CONTRACT } from "../src/model-contract.js";

const spec = JSON.parse(
  readFileSync(new URL("../../../packages/model-contract/feature-spec.json", import.meta.url), "utf8"),
) as { featureVersion: number; scalerVersion: number; modelVersion: number };

test("the platform contract is read from the shared feature spec, not a local copy", () => {
  assert.deepEqual(MODEL_CONTRACT, {
    featureVersion: spec.featureVersion,
    scalerVersion: spec.scalerVersion,
    modelVersion: spec.modelVersion,
  });
});

test("the wire payload carries exactly the active triple", () => {
  const p = contractPayload();
  assert.ok(hasCurrentModelContract(p));
  assert.deepEqual(p, {
    feature_version: spec.featureVersion,
    scaler_version: spec.scalerVersion,
    model_version: spec.modelVersion,
  });
});

test("legacy scaler-v1 weights are refused once the training-only scaler (v2) is active", () => {
  assert.ok(spec.scalerVersion >= 2);
  assert.equal(hasCurrentModelContract({ feature_version: 1, scaler_version: 1, model_version: 1 }), false);
});
