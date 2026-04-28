"""Indicator calculations.

Pure-pandas implementations chosen over TA-Lib so installation is
trivial on every platform. All functions return pandas Series aligned
to the input index; warm-up periods produce NaN.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    # Wilder smoothing: first value is simple average of `length` periods,
    # then EMA-style with alpha = 1/length.
    avg_gain = gain.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    out = out.where(avg_loss != 0, 100.0)  # all gains → RSI = 100
    return out


def stoch_rsi(
    close: pd.Series,
    rsi_length: int = 14,
    stoch_length: int = 14,
    k_smooth: int = 3,
    d_smooth: int = 3,
) -> tuple[pd.Series, pd.Series]:
    """Returns (%K, %D) of the Stochastic RSI, both scaled 0..100."""
    r = rsi(close, rsi_length)
    lowest = r.rolling(stoch_length).min()
    highest = r.rolling(stoch_length).max()
    raw = (r - lowest) / (highest - lowest).replace(0, np.nan) * 100.0
    raw = raw.fillna(0)  # flat RSI window → 0 by convention
    k = raw.rolling(k_smooth).mean()
    d = k.rolling(d_smooth).mean()
    return k, d


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def volume_sma(volume: pd.Series, length: int = 20) -> pd.Series:
    return volume.rolling(length).mean()
