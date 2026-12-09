"""Quantitative snapshot of currency pairs.

Price data comes from Yahoo Finance via the ``yfinance`` package (free, delayed,
for personal/research use; check Yahoo's terms before any commercial use). The
data source is isolated in ``load_prices`` so it can be swapped for a broker or
paid feed (OANDA, Polygon, Refinitiv, etc.) without touching the analytics.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


@dataclass
class PairStats:
    pair: str
    last: float
    as_of_utc: str
    chg_1d_pct: float
    chg_5d_pct: float
    chg_20d_pct: float
    realized_vol_20d_ann_pct: float
    atr14: float
    atr14_pct: float
    rsi14: float
    zscore_20d: float
    above_sma20: bool
    above_sma50: bool
    above_sma200: bool
    dist_52w_high_pct: float
    dist_52w_low_pct: float
    overnight_high: float | None
    overnight_low: float | None
    overnight_range_vs_atr: float | None
    pivot: float
    r1: float
    s1: float
    r2: float
    s2: float
    trend_regime: str

    def to_dict(self) -> dict:
        return {k: (round(v, 5) if isinstance(v, float) and not math.isnan(v) else v)
                for k, v in asdict(self).items()}


def yahoo_symbol(pair: str) -> str:
    p = pair.replace("/", "").upper()
    return p if p.endswith("=X") or "." in p or "-" in p else f"{p}=X"


def load_prices(pair: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (daily OHLC ~1y, hourly OHLC ~5d) indexed in UTC."""
    import yfinance as yf

    sym = yahoo_symbol(pair)
    daily = yf.download(sym, period="1y", interval="1d", progress=False, auto_adjust=False)
    hourly = yf.download(sym, period="5d", interval="60m", progress=False, auto_adjust=False)
    for df in (daily, hourly):
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if not df.empty:
            df.index = pd.to_datetime(df.index, utc=True)
    return daily, hourly


def _rsi(close: pd.Series, n: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return float((100 - 100 / (1 + rs)).iloc[-1])


def _atr(df: pd.DataFrame, n: int = 14) -> float:
    prev_close = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev_close).abs(),
                    (df["Low"] - prev_close).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / n, adjust=False).mean().iloc[-1])


def _pct(a: float, b: float) -> float:
    return (a / b - 1) * 100 if b else float("nan")


def compute_stats(pair: str, daily: pd.DataFrame, hourly: pd.DataFrame,
                  overnight_start_utc: datetime | None = None) -> PairStats:
    if len(daily) < 30:
        raise ValueError(f"not enough daily data for {pair}")
    close = daily["Close"].astype(float)
    last = float(hourly["Close"].iloc[-1]) if not hourly.empty else float(close.iloc[-1])
    as_of = (hourly.index[-1] if not hourly.empty else daily.index[-1]).strftime("%Y-%m-%d %H:%M UTC")

    rets = np.log(close).diff().dropna()
    vol = float(rets.tail(20).std() * math.sqrt(252) * 100)
    sma = {n: float(close.tail(n).mean()) for n in (20, 50, 200)}
    std20 = float(close.tail(20).std())
    atr = _atr(daily)

    # Overnight / Asian-session range: from 22:00 UTC the previous evening until now
    on_hi = on_lo = on_ratio = None
    if not hourly.empty:
        start = overnight_start_utc or (datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
                                        .replace(hour=22) - timedelta(days=1))
        window = hourly[hourly.index >= start]
        if not window.empty:
            on_hi, on_lo = float(window["High"].max()), float(window["Low"].min())
            on_ratio = (on_hi - on_lo) / atr if atr else None

    # Classic floor pivots from the last completed daily bar
    prev = daily.iloc[-2]
    h, l, c = float(prev["High"]), float(prev["Low"]), float(prev["Close"])
    p = (h + l + c) / 3

    above = {n: last > v for n, v in sma.items()}
    if above[50] and above[200] and sma[50] > sma[200]:
        regime = "uptrend"
    elif not above[50] and not above[200] and sma[50] < sma[200]:
        regime = "downtrend"
    else:
        regime = "range/mixed"

    year = daily.tail(252)
    return PairStats(
        pair=pair, last=last, as_of_utc=as_of,
        chg_1d_pct=_pct(last, float(close.iloc[-2])),
        chg_5d_pct=_pct(last, float(close.iloc[-6])),
        chg_20d_pct=_pct(last, float(close.iloc[-21])),
        realized_vol_20d_ann_pct=vol,
        atr14=atr, atr14_pct=atr / last * 100,
        rsi14=_rsi(close),
        zscore_20d=(last - sma[20]) / std20 if std20 else float("nan"),
        above_sma20=above[20], above_sma50=above[50], above_sma200=above[200],
        dist_52w_high_pct=_pct(last, float(year["High"].max())),
        dist_52w_low_pct=_pct(last, float(year["Low"].min())),
        overnight_high=on_hi, overnight_low=on_lo, overnight_range_vs_atr=on_ratio,
        pivot=p, r1=2 * p - l, s1=2 * p - h, r2=p + (h - l), s2=p - (h - l),
        trend_regime=regime,
    )


def correlation_matrix(pairs: list[str], closes: dict[str, pd.Series], days: int = 60) -> dict:
    frame = pd.DataFrame({p: np.log(s).diff() for p, s in closes.items() if p in pairs}).dropna().tail(days)
    if frame.empty:
        return {}
    return frame.corr().round(2).to_dict()


def snapshot(pairs: list[str]) -> dict:
    """Stats for every pair plus a 60-day return-correlation matrix. Failures are reported, not raised."""
    stats, closes, errors = {}, {}, {}
    for pair in pairs:
        try:
            daily, hourly = load_prices(pair)
            stats[pair] = compute_stats(pair, daily, hourly).to_dict()
            closes[pair] = daily["Close"].astype(float)
        except Exception as exc:  # network/data issues shouldn't kill the briefing
            log.warning("quant failed for %s: %s", pair, exc)
            errors[pair] = str(exc)
    return {"pairs": stats, "correlation_60d": correlation_matrix(pairs, closes), "errors": errors}
