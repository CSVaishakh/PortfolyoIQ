# PortfolioIQ research pipeline

This directory holds a reproducible evaluation of the rebalancing-necessity
detector and its federated design. Everything here runs on a CPU. Every number
in the reports and in the revised paper is regenerated from the configs in
`configs/`.

**Start here:** [`reports/FINAL_IMPLEMENTATION_REPORT.md`](reports/FINAL_IMPLEMENTATION_REPORT.md)

## Layout

| Path | Contents |
|---|---|
| `IMPLEMENTATION_AUDIT.md` | Pre-change audit of the repository and the original evaluation |
| `IMPLEMENTATION_PROGRESS.md` | Running log of the upgrade, by phase |
| `pfiq/` | Python package: market features, dated generator, splits, LR, federated simulation, backtester, metrics |
| `configs/` | One JSON config per experiment (seeds, periods, grids) |
| `experiments/phase*/` | One `run.py` per phase, plus its outputs (`results.json`, `tables/`, `run_meta.json`, `console.txt`) |
| `figures/` | All figures (PDF and PNG) produced by `scripts/make_figures.py` |
| `reports/` | One report per phase, the leakage audit, and the final report |
| `docs/` | Methodology, data provenance, security/privacy, reproduction, limitations, evaluation guide |
| `scripts/` | Membership builder, price fetcher, contract writer, figure maker, TS parity oracle |
| `tests/` | pytest suite (temporal integrity, parity with TS, LR, FedAvg, constituent mode, backtest) |
| `data/raw`, `data/reference` | Source snapshots (Wikipedia NIFTY 50 page) and the point-in-time membership table |
| `data/derived/` | Generated datasets and the price matrix (git-ignored, rebuilt deterministically) |

## Phases

| Phase | Report | Experiment |
|---|---|---|
| 0. Audit and baseline reproduction | `IMPLEMENTATION_AUDIT.md` | `experiments/phase0_baseline/` |
| 1. Temporal validation and leakage | `reports/phase1_temporal_report.md`, `reports/phase1_leakage_audit.md` | `experiments/phase1_temporal/` |
| 2. Federated learning | `reports/phase2_federated_report.md`, `docs/SECURITY_AND_PRIVACY.md` | `experiments/phase2_federated/` |
| 3. Real-price simulation | `reports/phase3_simulation_report.md`, `docs/DATA_PROVENANCE.md` | `experiments/phase3_simulation/` |
| 4. Portfolio backtest | `reports/phase4_backtesting_report.md` | `experiments/phase4_backtesting/` |
| 5. Paper and docs | `../paper/paper.pdf` (tables from `../paper/scripts/make_tables.py`), `docs/` | — |

## Docs

- [Methodology](docs/METHODOLOGY.md): every definition and equation
- [Data provenance](docs/DATA_PROVENANCE.md): sources, hashes, coverage, caveats
- [Federated learning](docs/FEDERATED_LEARNING.md): protocol, simulation and how it maps to the platform
- [Security and privacy](docs/SECURITY_AND_PRIVACY.md): what is and is not claimed
- [Model evaluation](docs/MODEL_EVALUATION.md): which metric answers which question
- [Reproduction](docs/REPRODUCTION.md): exact commands
- [Known limitations](docs/KNOWN_LIMITATIONS.md)

## Quick start

```bash
cd research
uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m pytest tests -q
```
See `docs/REPRODUCTION.md` for the full sequence.
