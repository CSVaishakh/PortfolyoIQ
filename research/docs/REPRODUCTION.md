# Reproduction guide

Everything below runs on a CPU laptop. Paths are relative to the repository root.
Total wall time is about 15 minutes, plus a one-time price download of about
5 minutes (network).

## 0. Environment

```bash
cd research
uv venv --python 3.11 .venv            # or: python3.11 -m venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
cd ..
bun install                            # only needed for the TS parity oracle and the app test suites
```

Pinned stack: Python 3.11, numpy 2.2.6, pandas 2.3.3, scikit-learn 1.7.2,
scipy 1.15.3, matplotlib 3.10.0, pytest 8.3.4. These are the same numerical pins
as `apps/model-service/requirements.txt`. Each experiment writes its exact
environment, input hashes and git state to `run_meta.json`.

## 1. Baseline (original paper, unchanged methodology)

```bash
research/.venv/bin/python research/experiments/phase0_baseline/reproduce_baseline.py
```
Writes `research/experiments/phase0_baseline/results.json`. Expected result:
all 117 scalars equal `paper/figures/results.json` (test AUC 0.6489).

## 2. Data

```bash
research/.venv/bin/python research/scripts/build_membership.py          # offline, from the saved Wikipedia snapshot
research/.venv/bin/python research/scripts/fetch_constituent_prices.py  # network (Yahoo), cached in data/raw/yahoo/
```
The other datasets (v2 factor, phase-2 clients, v3 constituent) are generated
deterministically by the experiment scripts below. Expected SHA-256 hashes are
listed in `research/docs/DATA_PROVENANCE.md`.

## 3. Experiments (run in order)

```bash
PY=research/.venv/bin/python
$PY research/experiments/phase1_temporal/run.py        # ~2 min; writes dataset v2
$PY research/scripts/make_contract.py                  # feature-spec v2, parity fixtures, apps/model-service/dataset-v2.csv
$PY research/experiments/phase2_federated/run.py       # ~3.5 min
$PY research/experiments/phase3_simulation/run.py      # ~3 min; writes dataset v3
$PY research/experiments/phase4_backtesting/run.py     # ~5 min, 4 worker processes
$PY research/scripts/make_figures.py all
```

Each experiment reads `research/configs/<phase>.json` and writes into
`research/experiments/<phase>/`:
- `results.json` (or `summary.json` + `runs.csv`)
- `tables/*.csv`
- `run_meta.json`
- `console.txt` when run as shown in the reports

Figures go to `research/figures/`.

`make_contract.py` **overwrites** `packages/model-contract/feature-spec.json`,
`packages/model-contract/parity-fixtures.json` and
`apps/model-service/dataset-v2.csv`. After running it, re-run the app test suites
(step 4). The script asserts that the scaler it writes equals the Phase 1 train
moments exactly.

## 4. Tests

```bash
cd research && .venv/bin/python -m pytest tests -q && cd ..   # research package (45)
cd apps/model-service && npm test && cd ../..                  # 20; uses apps/model-service/.venv (FastAPI)
cd apps/platform-service && npm test && cd ../..               # 61 + 1 skipped without Postgres (node --test; not `bun test`)
cd apps/react-client && npm test && cd ../..                   # 53
```

The research parity tests call the production TypeScript feature code through
`node --import tsx`. They skip if `bun install` has not been run.
`apps/react-client/lib/localObjective.test.ts` trains the TF.js model, which takes
about 3 s on CPU.

## 5. Paper

```bash
research/.venv/bin/python paper/scripts/make_tables.py   # paper/tables/r*.tex + paper/numbers.tex from experiment outputs
cd paper && latexmk -pdf paper.tex
```

## Determinism

All randomness is seeded from the configs, and worker pools return results in
input order. What has been verified:
- the baseline reproduces the original 117 scalars exactly;
- the generator is deterministic (`tests/test_temporal.py`, `tests/test_constituent.py`);
- `make_contract.py` reproduces the Phase 1 scaler and coefficients exactly.

Full re-runs of Phases 2–4 were not repeated to check bit-identity. Timing fields
(`elapsed_seconds`, FedAvg wall-clock) depend on the machine.
