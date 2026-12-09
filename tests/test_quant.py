import numpy as np
import pandas as pd

from forex_agent.quant import compute_stats, correlation_matrix


def _frame(n, freq, start="2026-01-01"):
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    close = pd.Series(1.10 + np.cumsum(np.random.default_rng(1).normal(0, 0.003, n)), index=idx)
    return pd.DataFrame({"Open": close, "High": close + 0.004, "Low": close - 0.004, "Close": close})


def test_compute_stats_sane():
    s = compute_stats("EURUSD", _frame(260, "B"), _frame(100, "h", "2026-12-05"))
    assert 0 <= s.rsi14 <= 100
    assert s.atr14 > 0 and s.realized_vol_20d_ann_pct > 0
    assert s.s2 < s.s1 < s.pivot < s.r1 < s.r2
    assert s.trend_regime in {"uptrend", "downtrend", "range/mixed"}


def test_correlation_matrix():
    a, b = _frame(100, "B")["Close"], _frame(100, "B")["Close"]
    m = correlation_matrix(["A", "B"], {"A": a, "B": b})
    assert m["A"]["B"] == 1.0
