"""Download daily adjusted closes for every historical NIFTY 50 member (2011+).

Source: Yahoo Finance chart API (v8), daily bars, `adjclose` (split- and
dividend-adjusted). Raw JSON responses are cached under research/data/raw/yahoo/
(git-ignored) so the download is done once; the derived matrix and a coverage
report are written to research/data/derived/.

Ticker resolution: each NSE symbol is tried against an ordered candidate list
(renamed companies are listed under their current Yahoo ticker, which normally
carries the full pre-rename history). A symbol with no retrievable history is
recorded as MISSING in the coverage report; it is never silently replaced by a
different company.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PIT = json.loads((ROOT / "data" / "reference" / "nifty50_pit.json").read_text())
RAW = ROOT / "data" / "raw" / "yahoo"
DERIVED = ROOT / "data" / "derived"
P1, P2 = 1293840000, 1785542400  # 2011-01-01 .. 2026-08-01 UTC

CANDIDATES = {
    "INFRATEL": ["INDUSTOWER.NS", "INFRATEL.NS"],
    "IBULHSGFIN": ["SAMMAANCAP.NS", "IBULHSGFIN.NS"],
    "TMPV": ["TATAMOTORS.NS", "TMPV.NS"],
    "UNITDSPR": ["UNITDSPR.NS", "MCDOWELL-N.NS"],
    "ETERNAL": ["ETERNAL.NS", "ZOMATO.NS"],
    "LTIM": ["LTIM.NS", "LTM.NS", "LTI.NS"],
    "VEDL": ["VEDL.NS", "SESAGOA.NS"],
    "IDFC": ["IDFC.NS"],
    "CAIRN": ["CAIRN.NS"],
    "HDFC": ["HDFC.NS"],
    "RANBAXY": ["RANBAXY.NS"],
    "STER": ["STER.NS", "STERLITE.NS"],
}


def fetch(ticker: str) -> dict | None:
    cache = RAW / f"{ticker}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
           f"?period1={P1}&period2={P2}&interval=1d&events=div%2Csplits")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research data fetch)"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read())
            cache.write_text(json.dumps(data))
            time.sleep(1.5)
            return data
        except urllib.error.HTTPError as e:
            if e.code == 404:
                cache.write_text(json.dumps({"chart": {"result": None, "error": "404"}}))
                return None
            time.sleep(5 * (attempt + 1))
        except Exception:  # noqa: BLE001 - network flakiness; retried
            time.sleep(5 * (attempt + 1))
    return None


def to_series(data: dict | None) -> pd.Series | None:
    try:
        res = data["chart"]["result"][0]
        ts = res["timestamp"]
        adj = res["indicators"]["adjclose"][0]["adjclose"]
    except (TypeError, KeyError, IndexError):
        return None
    idx = pd.to_datetime(pd.Series(ts), unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata").dt.date
    s = pd.Series(adj, index=pd.Index(idx, name="date"), dtype=float)
    s = s[~s.index.duplicated(keep="last")].dropna()
    s = s[s > 0]
    return s if len(s) > 20 else None


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    DERIVED.mkdir(parents=True, exist_ok=True)
    cols, coverage = {}, []
    for sym in PIT["symbols"]:
        got = None
        for t in CANDIDATES.get(sym, [f"{sym}.NS"]):
            s = to_series(fetch(t))
            if s is not None:
                got = (t, s)
                break
        if got is None:
            coverage.append({"symbol": sym, "ticker": None, "status": "MISSING"})
            print(f"MISSING {sym}", file=sys.stderr)
            continue
        t, s = got
        cols[sym] = s
        coverage.append({"symbol": sym, "ticker": t, "status": "OK", "first": str(s.index.min()),
                         "last": str(s.index.max()), "n_obs": int(len(s))})
        print(f"OK {sym:12s} {t:16s} {s.index.min()} -> {s.index.max()} ({len(s)})")
    df = pd.DataFrame(cols).sort_index()
    df.index = pd.to_datetime(df.index)
    df.to_csv(DERIVED / "constituent_adjclose.csv.gz", float_format="%.6f")
    (DERIVED / "constituent_coverage.json").write_text(json.dumps(coverage, indent=1))
    print(f"{df.shape[1]} symbols x {df.shape[0]} dates; missing: {[c['symbol'] for c in coverage if c['status'] != 'OK']}")


if __name__ == "__main__":
    main()
