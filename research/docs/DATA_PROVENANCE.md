# Data provenance

Every input used by the research pipeline, where it came from, how it was
transformed, and what it cannot support. SHA-256 hashes were computed on
2026-12-15; `research/pfiq/runlog.py` re-records the hashes of each experiment's
inputs in its `run_meta.json`.

## 1. Market index series (NIFTY 50)

| Item | Value |
|---|---|
| File | `apps/react-client/public/dataset/nifty50-15y.csv` (pre-existing in the repo, also served to the browser) |
| SHA-256 | `fc80c5eb0959b11d4a251859aea5ade906a96e0bc0ebba2fadf922fac92eeb99` |
| Range | 2011-08-01 to 2026-07-31, daily OHLC, `Close` used |
| Rows | 3,706 rows. 28 rows have an empty close and are dropped, leaving **3,678 trading sessions** |
| Origin | Yahoo Finance `^NSEI` export (the format matches; how the original authors downloaded it is not recorded) |

Caveats: this is a price index, not a total-return index, so dividends are missing
from all market features. Volume is zero before about 2013. The 28 empty rows are
NSE holidays or vendor gaps. They are removed, never filled.

## 2. Point-in-time NIFTY 50 membership

| Item | Value |
|---|---|
| Raw snapshot | `research/data/raw/nifty50_wikipedia_2026-12-15.wiki`, SHA-256 `0e5ecf83…96ec` |
| Source URL | `https://en.wikipedia.org/w/index.php?title=NIFTY_50&action=raw` (fetched 2026-12-15) |
| Builder | `research/scripts/build_membership.py` |
| Output | `research/data/reference/nifty50_pit.json`, SHA-256 `07cab1bc…bf0b` |
| Content | 47 dated replacements since 2011-01-01; 48 membership periods; 94 distinct symbols; sector for each symbol |

**Method.** The current constituent list is the anchor. Membership on an earlier
date is rebuilt by undoing, newest first, every replacement dated after that date.
The script asserts that **exactly 50 members** exist in every period. A missing or
misdated row in the source table would break this count.

**Manual mappings (auditable, in the script).** `NAME_TO_SYMBOL` maps the company
names in the change table to NSE symbols. `REMOVED_SECTORS` gives sectors for
companies that are no longer listed. Renames are collapsed to one symbol:
Sesa Goa / Sesa Sterlite / Vedanta → `VEDL`; Tata Motors → `TMPV` (the post-2025
demerger listing); Bharti Infratel → Indus Towers (`INDUSTOWER.NS`); United
Spirits → `UNITDSPR`.

**Caveats.**
- The change table was compiled by Wikipedia editors. It has not been checked line
  by line against NSE press releases.
- The table includes a replacement dated **2026-09-30 (WIPRO → BSE)**. That date
  is after the last price observation (2026-07-31), so it has no effect on any
  experiment.
- Effective dates are the dates listed in the source. Index weights are not used
  anywhere: portfolios are synthetic, and their weights come from the generator.

## 3. Constituent prices

| Item | Value |
|---|---|
| Fetcher | `research/scripts/fetch_constituent_prices.py` |
| Source | Yahoo Finance chart API v8, daily `adjclose` (split- and dividend-adjusted) |
| Raw cache | `research/data/raw/yahoo/` (git-ignored, about 1 JSON file per ticker) |
| Output | `research/data/derived/constituent_adjclose.csv.gz`, SHA-256 `9aadeaf4…cc1d`; `constituent_coverage.json` |
| Coverage | **87 of 94** symbols; 96.4 % of member-sessions have a price |

**Missing (delisted, no history retrievable):** CAIRN, HDFC, IDFC, JPASSOCIAT,
RANBAXY, RELCAPITAL, STER. These symbols are **never replaced by a different
company**. On sessions where they were members, the eligible universe simply has
fewer names: at least 43 eligible members (the 2011 average is 43.5), and the
full 50 from 2024 onward.

**Ticker fallbacks:** `LTIM` → `LTM.NS`. Renamed companies are fetched under their
current Yahoo ticker, which normally carries the full history from before the
rename.

**Survivorship.** The membership table is point-in-time, so stocks that later
left the index are included while they were members. Missing prices are
concentrated in names that were delisted *because* they were acquired or
failed (HDFC merged into HDFC Bank; Ranbaxy into Sun Pharma; RELCAPITAL, JP
Associates and Sterlite collapsed or were restructured). The constituent universe
is therefore still mildly survivor-biased in 2011–2016. The direction of the bias
is roughly known (failed names are under-represented), but its size is not
quantified.

**Yahoo caveats:** adjusted closes are revised retroactively when a corporate
action occurs, so a re-download can change the history. The raw cache and the
hash above pin the version that was used. Yahoo data are not an audited source.

## 4. Derived datasets

| File | Built by | SHA-256 | Notes |
|---|---|---|---|
| `research/data/derived/dataset_v2_factor.csv.gz` | `experiments/phase1_temporal/run.py` | `c34055d7…0712` | 30,000 dated samples, factor-model returns (as in the original generator, but dated) |
| `research/data/derived/dataset_phase2_clients.csv.gz` | `experiments/phase2_federated/run.py` | `96052992…60ee` | v2 corpus plus client profile assignments |
| `research/data/derived/dataset_v3_constituent.csv.gz` | `experiments/phase3_simulation/run.py` | `9e33f09f…c01f2` | 30,000 samples priced from real constituent paths |
| `apps/model-service/dataset-v2.csv` | `research/scripts/make_contract.py` | `c8c97522…3d4` | Serving corpus for the model service: dated, split column, 6.3 MB |

The `research/data/derived/` files are git-ignored and are rebuilt
deterministically from the configs (fixed seeds). The hashes above let you check
that a rebuild is bit-identical.

## 5. What these data cannot support

- **No transaction-cost microstructure.** No bid-ask spread, depth or impact data
  were available, so costs are a flat proportional rate per unit of turnover
  (10 / 20 / 35 / 50 bps scenarios). Turnover-dependent or size-dependent costs
  are not modelled.
- **No taxes** (Indian STCG/LTCG) and no securities transaction tax beyond what
  the flat rate implicitly includes.
- **No real user portfolios.** All portfolios are synthetic, sampled from the
  generator's baskets. Results describe that synthetic population, not retail
  investors.
- **No risk-free series.** The Sharpe ratio uses a constant 6 % annual rate,
  an approximation of 91-day T-bill yields over 2023–2026. Results are also
  reported at rf = 0.
