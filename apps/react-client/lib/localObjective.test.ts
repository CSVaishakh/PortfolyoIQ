/**
 * Federated objective consistency.
 *
 * FedAvg averages client models, which is only meaningful if every client
 * minimises the same objective as the server:
 *     J(w, b) = mean log-loss + (lambda/2) ||w||^2,   lambda = 1 / (C n)
 * (sklearn LogisticRegression(C) up to a constant factor; see
 * research/docs/METHODOLOGY.md §5 and research/tests/test_lr.py).
 *
 * The TF.js trainer must converge to the exact optimum of J, computed here by
 * Newton's method, and not to the optimum of some differently scaled penalty.
 */

import assert from "node:assert/strict";
import test from "node:test";

function lcg(seed: number) {
  let s = seed >>> 0;
  return () => ((s = (1664525 * s + 1013904223) >>> 0) / 2 ** 32);
}

function makeData(n: number) {
  const u = lcg(7);
  const X: number[][] = [];
  const y: number[] = [];
  for (let i = 0; i < n; i++) {
    const x = [2 * u() - 1, 2 * u() - 1].map((v) => v * 1.7);
    const p = 1 / (1 + Math.exp(-(1.0 * x[0]! - 0.5 * x[1]! + 0.2)));
    X.push(x);
    y.push(u() < p ? 1 : 0);
  }
  return { X, y };
}

/** Exact minimiser of J by Newton's method on (w1, w2, b); intercept unpenalised. */
function exactOptimum(X: number[][], y: number[], C: number): number[] {
  const n = y.length;
  const lam = 1 / (C * n);
  let th = [0, 0, 0];
  for (let it = 0; it < 50; it++) {
    const g = [lam * th[0]!, lam * th[1]!, 0];
    const H = [[lam, 0, 0], [0, lam, 0], [0, 0, 0]];
    for (let i = 0; i < n; i++) {
      const z = [X[i]![0]!, X[i]![1]!, 1];
      const p = 1 / (1 + Math.exp(-(th[0]! * z[0]! + th[1]! * z[1]! + th[2]!)));
      for (let a = 0; a < 3; a++) {
        g[a]! += ((p - y[i]!) * z[a]!) / n;
        for (let b = 0; b < 3; b++) H[a]![b]! += (p * (1 - p) * z[a]! * z[b]!) / n;
      }
    }
    // solve H d = g (3x3, Cramer's rule)
    const det = (m: number[][]) =>
      m[0]![0]! * (m[1]![1]! * m[2]![2]! - m[1]![2]! * m[2]![1]!) -
      m[0]![1]! * (m[1]![0]! * m[2]![2]! - m[1]![2]! * m[2]![0]!) +
      m[0]![2]! * (m[1]![0]! * m[2]![1]! - m[1]![1]! * m[2]![0]!);
    const D = det(H);
    const d = [0, 1, 2].map((k) => det(H.map((row, r) => row.map((v, c) => (c === k ? g[r]! : v)))) / D);
    th = th.map((v, k) => v - d[k]!);
    if (Math.hypot(...d) < 1e-12) break;
  }
  return th;
}

test("the browser trainer converges to the shared federated objective's optimum", async () => {
  const { X, y } = makeData(400);
  const C = 0.05; // strong enough that a wrongly scaled penalty would be visible
  const target = exactOptimum(X, y, C);

  const { default: LogisticRegression } = await import("../ts-model/logisticRegression");
  const model = new LogisticRegression({ C, max_iter: 1500, lr: 0.05, batchSize: y.length });
  model.setWeights([[0, 0]], [0]); // warm start, as a federated client would
  await model.fit(X, y);
  const { coef, intercept } = model.getWeights();
  const got = [coef[0]![0]!, coef[0]![1]!, intercept[0]!];

  got.forEach((v, k) => {
    assert.ok(Math.abs(v - target[k]!) < 5e-3, `param ${k}: tfjs ${v} vs exact ${target[k]}`);
  });
  // the penalty actually binds: the optimum is visibly shrunk relative to C -> infinity
  const unpenalised = exactOptimum(X, y, 1e9);
  assert.ok(Math.abs(unpenalised[0]! - target[0]!) > 0.05, "test is not sensitive to the penalty");
});
