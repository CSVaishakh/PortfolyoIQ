"""NIFTY 50 market series and the four market features.

The feature arithmetic is a line-for-line port of
apps/react-client/lib/marketData.ts::computeMarketFeatures, applied to the same
cleaned series (rows with a missing/non-positive close are dropped, exactly as
parseNiftyCSV does). Every feature at index i uses closes[0..i] only.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import MARKET_CSV

MIN_IDX = 89  # first index with a full 90-close window (TS: idx >= 89)


@dataclass(frozen=True)
class Market:
    dates: pd.DatetimeIndex
    close: np.ndarray            # float64, cleaned
    ret30: np.ndarray            # NaN where undefined
    vol30: np.ndarray
    dd90: np.ndarray
    trend: np.ndarray

    def __len__(self) -> int:
        return len(self.close)

    def index_of(self, date) -> int:
        """Index of the first session on or after `date`."""
        return int(self.dates.searchsorted(pd.Timestamp(date), side="left"))

    def features(self, i: int) -> np.ndarray:
        return np.array([self.ret30[i], self.vol30[i], self.dd90[i], self.trend[i]])


def load_market(path=MARKET_CSV) -> Market:
    raw = pd.read_csv(path)
    close = pd.to_numeric(raw["Close"], errors="coerce")
    ok = close.notna() & (close > 0)
    df = pd.DataFrame({"date": pd.to_datetime(raw.loc[ok, "Date"]), "close": close[ok].astype(float)})
    df = df.sort_values("date").reset_index(drop=True)
    c = df["close"].to_numpy()
    return Market(pd.DatetimeIndex(df["date"]), c, *market_features(c))


def market_features(c: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    n = len(c)
    ret30 = np.full(n, np.nan)
    vol30 = np.full(n, np.nan)
    dd90 = np.full(n, np.nan)
    trend = np.full(n, np.nan)
    daily = np.full(n, np.nan)
    daily[1:] = c[1:] / c[:-1] - 1.0
    for i in range(MIN_IDX, n):
        ret30[i] = c[i] / c[i - 30] - 1.0
        r = daily[i - 29:i + 1]
        vol30[i] = np.sqrt(np.mean((r - r.mean()) ** 2))  # population std, as in TS
        hc = c[i - 89:i + 1].max()
        dd90[i] = (c[i] - hc) / hc
        ma20 = c[i - 19:i + 1].mean()
        ma50 = c[i - 49:i + 1].mean()
        trend[i] = 1.0 if ma20 > ma50 else 0.0
    return ret30, vol30, dd90, trend
