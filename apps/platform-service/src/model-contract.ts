/**
 * Versioned contract for every coefficient vector stored or aggregated by the
 * platform. A weight has no meaning without these versions: the same slot can
 * represent a different feature or scaling transform after a client update.
 *
 * The versions are read from packages/model-contract/feature-spec.json — the
 * same artifact the browser and the model service load — so the three tiers can
 * never disagree about which contract is active. The path is resolved relative
 * to this module, which sits at the same depth in src/ (tsx) and dist/ (node).
 */
import { readFileSync } from "node:fs";

interface FeatureSpecVersions {
  featureVersion: number;
  scalerVersion: number;
  modelVersion: number;
}

const SPEC_URL = new URL("../../../packages/model-contract/feature-spec.json", import.meta.url);
const spec = JSON.parse(readFileSync(SPEC_URL, "utf8")) as FeatureSpecVersions;

for (const key of ["featureVersion", "scalerVersion", "modelVersion"] as const) {
  if (!Number.isInteger(spec[key]) || spec[key] < 1) {
    throw new Error(`feature-spec.json has an invalid ${key}: ${String(spec[key])}`);
  }
}

export const MODEL_CONTRACT = {
  featureVersion: spec.featureVersion,
  scalerVersion: spec.scalerVersion,
  modelVersion: spec.modelVersion,
} as const;

export interface ModelContractPayload {
  feature_version: number;
  scaler_version: number;
  model_version: number;
}

/** The contract triple in the wire format the model service expects. */
export function contractPayload(): ModelContractPayload {
  return {
    feature_version: MODEL_CONTRACT.featureVersion,
    scaler_version: MODEL_CONTRACT.scalerVersion,
    model_version: MODEL_CONTRACT.modelVersion,
  };
}

export function hasCurrentModelContract(payload: ModelContractPayload): boolean {
  return payload.feature_version === MODEL_CONTRACT.featureVersion
    && payload.scaler_version === MODEL_CONTRACT.scalerVersion
    && payload.model_version === MODEL_CONTRACT.modelVersion;
}
