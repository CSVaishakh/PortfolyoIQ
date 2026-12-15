# Known limitations

## Data
- **Synthetic portfolios.** Holdings come from the generator's basket profiles.
  There are no real investor portfolios, cash flows (contributions or
  withdrawals) or taxes.
- **One market, one path.** The data cover NIFTY 50 from 2011 to 2026. The test
  period has 882 sessions. Differences between rebalancing strategies of a few
  tenths of a percent a year cannot be detected with them.
- **Membership.** Point-in-time membership comes from the Wikipedia change table
  and has not been checked against NSE circulars.
- **Delisted names.** Seven delisted symbols (CAIRN, HDFC, IDFC, JPASSOCIAT,
  RANBAXY, RELCAPITAL, STER) have no prices, so they are never held. This leaves
  mild survivor bias in 2011–2016. HDFC was a member until 2023-07-13.
- **Prices.** Yahoo adjusted closes are unaudited and are revised
  retroactively. The version used is pinned by SHA-256.
- **Market index.** The index series is price-only (no dividends) and has 28
  empty sessions, which are dropped.
- **Factor generator.** Factor mode (dataset v2, the served corpus) is a
  reconstruction of the original generator, whose source was missing. Its
  reversion term creates predictability that real returns do not show: at
  A = 0, AUC is 0.611 for factor mode against 0.527 for real returns.

## Model and labels
- **Mechanical predictability.** The learnable part of the label is mostly the
  ex-ante variance term, which is computable at the decision date. Evidence of
  return-timing skill is weak.
- **Calibration does not transfer.** The served (factor-trained) model has
  ECE 0.117 on real-return data.
- **Validation regime.** Validation (2020–2022) is an unusual regime: the COVID
  crash, with high dispersion. Validation AUC exceeds test AUC in constituent mode,
  and thresholds chosen there may not be optimal later.
- **Elapsed time.** Elapsed time is exact in simulation. A real client would have
  to infer it from transaction history.

## Federated learning
- Clients are simulated from one generator, so their heterogeneity is controlled
  rather than natural.
- The deployed aggregation is disabled by default, and browser contributions are
  paused. Browsers have no outcome-labeled local data.
- **No privacy guarantee.** There is no differential privacy and no secure
  aggregation. Updates can leak information about local data.
- **No robust aggregation.** Norm clipping does not stop a persistent
  sign-flip attacker.
- The browser trainer uses Adam rather than SGD. Its objective now matches the
  server's (tested), but its optimization path differs from the simulation's.

## Backtest
- Costs are a flat proportional rate, with no spread, impact or liquidity model.
- The risk-free rate is constant (6 %, plus a 0 % variant).
- Holdings are fixed and not reconstituted. Fractional shares are allowed.
- The paper's band rule (C) is degenerate for portfolios with unequal targets.
  It is reported as specified, alongside a corrected comparator (C′).

## Engineering
- `make_contract.py` overwrites the shared contract and the serving dataset.
  After running it, re-run all four test suites.
- The platform integration test that needs Postgres is skipped without a
  database.
- The research parity tests need `bun install` (for tsx).
