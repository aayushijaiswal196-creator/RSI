"""Signal generation engine.

Operates only on **closed** candles (we drop the last partial bar before
running rules) so signals never repaint.

Rules (per spec):
    BUY   : K was below 20 within the last `lookback_extreme_bars` AND K > prev_K
    SELL  : K was above 80 within the last `lookback_extreme_bars` AND K < prev_K
    EXIT_BUY  : K crosses above 80
    EXIT_SELL : K crosses below 20

Optional filters:
    EMA200 trend filter       — BUY only when close > EMA, SELL only when close < EMA
    Volume confirmation       — current volume > multiplier × SMA(volume, 20)
    Multi-timeframe trend     — caller injects HTF Stoch RSI; signal must align
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

import numpy as np
import pandas as pd

from .indicators import ema, stoch_rsi, volume_sma
from .schemas import StrategyConfig


@dataclass
class Signal:
    type: str  # BUY | SELL | EXIT_BUY | EXIT_SELL
    bar_time: datetime
    price: float
    k: float
    d: float
    strength: float
    note: str | None = None


def compute_indicators(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    """Returns df enriched with k, d, ema, vol_sma columns."""
    out = df.copy()
    k, d = stoch_rsi(out["close"], cfg.rsi_length, cfg.stoch_length, cfg.k_smooth, cfg.d_smooth)
    out["k"] = k
    out["d"] = d
    out["ema"] = ema(out["close"], cfg.ema_length) if cfg.use_ema_filter else np.nan
    out["vol_sma"] = volume_sma(out["volume"], cfg.volume_lookback) if cfg.use_volume_filter else np.nan
    return out


def _strength(k: float, prev_k: float, kind: str) -> float:
    """Signal confidence in [0, 1]. Higher when extreme is deeper and slope is steeper."""
    slope = abs(k - prev_k)
    if kind in ("BUY", "EXIT_SELL"):
        depth = max(0.0, 20.0 - prev_k) if kind == "BUY" else max(0.0, 20.0 - k)
    else:  # SELL, EXIT_BUY
        depth = max(0.0, prev_k - 80.0) if kind == "SELL" else max(0.0, k - 80.0)
    raw = (depth / 20.0) * 0.6 + min(slope / 15.0, 1.0) * 0.4
    return float(min(max(raw, 0.05), 1.0))


_INTERVAL_MINUTES: dict[str, int] = {
    "1m": 1, "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "4h": 240, "1d": 24 * 60,
}


def bar_close_time(bar_time: datetime, timeframe: str) -> datetime:
    """Return the bar's close time (== open time + interval).

    A signal at bar `t` can only be acted on at `t + interval` (= the bar's
    close, == the next bar's open). Using this for trade entry/exit gives
    accurate execution timestamps instead of the bar's open time.
    """
    minutes = _INTERVAL_MINUTES.get(timeframe, 5)
    return bar_time + pd.Timedelta(minutes=minutes).to_pytimedelta()


def _drop_partial_last_bar(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Drop the most recent bar if it isn't yet closed.

    Heuristic: if last bar's timestamp + interval > now, it's still forming.
    """
    if df.empty:
        return df
    interval_minutes = {
        "1m": 1, "5m": 5, "15m": 15, "30m": 30,
        "1h": 60, "4h": 240, "1d": 24 * 60,
    }.get(timeframe, 5)
    last_ts = df.index[-1]
    expected_close = last_ts + pd.Timedelta(minutes=interval_minutes)
    now = pd.Timestamp.now(tz="UTC")
    if expected_close > now:
        return df.iloc[:-1]
    return df


def _passes_filters(
    row: pd.Series,
    cfg: StrategyConfig,
    side: str,
    htf_trend: str | None,
) -> tuple[bool, str | None]:
    """Returns (allowed, rejection_reason)."""
    if cfg.use_ema_filter and not pd.isna(row.get("ema")):
        if side == "BUY" and row["close"] <= row["ema"]:
            return False, "below EMA200"
        if side == "SELL" and row["close"] >= row["ema"]:
            return False, "above EMA200"

    if cfg.use_volume_filter and not pd.isna(row.get("vol_sma")):
        threshold = row["vol_sma"] * cfg.volume_multiplier
        if row["volume"] < threshold:
            return False, "low volume"

    if cfg.use_mtf_filter and htf_trend is not None:
        if side == "BUY" and htf_trend == "BEARISH":
            return False, "HTF bearish"
        if side == "SELL" and htf_trend == "BULLISH":
            return False, "HTF bullish"

    return True, None


def htf_trend_from_k(k_series: pd.Series) -> str:
    """Crude higher-timeframe trend label from Stoch RSI K."""
    valid = k_series.dropna()
    if len(valid) < 2:
        return "NEUTRAL"
    last, prev = valid.iloc[-1], valid.iloc[-2]
    if last > 50 and last >= prev:
        return "BULLISH"
    if last < 50 and last <= prev:
        return "BEARISH"
    return "NEUTRAL"


def generate_signals(
    df_with_ind: pd.DataFrame,
    cfg: StrategyConfig,
    timeframe: str,
    htf_trend: str | None = None,
) -> tuple[list[Signal], pd.DataFrame]:
    """Walk the dataframe and emit signals respecting one-trade-at-a-time.

    Returns (signals, closed_df) where closed_df has the partial bar removed.
    """
    closed = _drop_partial_last_bar(df_with_ind, timeframe)
    signals: list[Signal] = []
    if len(closed) < cfg.rsi_length + cfg.stoch_length + cfg.k_smooth + 2:
        return signals, closed

    position: str | None = None  # None | "LONG" | "SHORT"
    last_emitted_idx: int | None = None
    lookback = max(1, cfg.lookback_extreme_bars)

    k = closed["k"].values
    d = closed["d"].values
    close = closed["close"].values
    times = closed.index.to_pydatetime()

    for i in range(1, len(closed)):
        if np.isnan(k[i]) or np.isnan(k[i - 1]):
            continue

        prev_k, cur_k = k[i - 1], k[i]
        cur_d = d[i] if not np.isnan(d[i]) else cur_k
        cur_close = close[i]
        bar_time = times[i]
        row = closed.iloc[i]

        # Window of K values up to and including prev bar — used to confirm
        # that K *was* in the extreme zone before turning.
        window_start = max(0, i - lookback)
        window = k[window_start:i + 1]

        # Exit checks first (they free the slot for a fresh entry).
        if position == "LONG" and prev_k < 80 <= cur_k:
            sig = Signal(
                "EXIT_BUY", bar_time, float(cur_close), float(cur_k), float(cur_d),
                _strength(cur_k, prev_k, "EXIT_BUY"), "K crossed above 80",
            )
            signals.append(sig)
            position = None
            last_emitted_idx = i
            continue
        if position == "SHORT" and prev_k > 20 >= cur_k:
            sig = Signal(
                "EXIT_SELL", bar_time, float(cur_close), float(cur_k), float(cur_d),
                _strength(cur_k, prev_k, "EXIT_SELL"), "K crossed below 20",
            )
            signals.append(sig)
            position = None
            last_emitted_idx = i
            continue

        if position is not None or last_emitted_idx == i:
            continue

        # BUY: K was oversold and is now turning up.
        if (window <= cfg.oversold).any() and cur_k > prev_k:
            ok, reason = _passes_filters(row, cfg, "BUY", htf_trend)
            if ok:
                sig = Signal(
                    "BUY", bar_time, float(cur_close), float(cur_k), float(cur_d),
                    _strength(cur_k, prev_k, "BUY"),
                    "K turning up from oversold",
                )
                signals.append(sig)
                position = "LONG"
                last_emitted_idx = i
                continue

        # SELL: K was overbought and is now turning down.
        if (window >= cfg.overbought).any() and cur_k < prev_k:
            ok, reason = _passes_filters(row, cfg, "SELL", htf_trend)
            if ok:
                sig = Signal(
                    "SELL", bar_time, float(cur_close), float(cur_k), float(cur_d),
                    _strength(cur_k, prev_k, "SELL"),
                    "K turning down from overbought",
                )
                signals.append(sig)
                position = "SHORT"
                last_emitted_idx = i

    return signals, closed


def dedupe_recent(signals: Iterable[Signal], known_keys: set[tuple[str, datetime]]) -> list[Signal]:
    """Filter out signals already known by (type, bar_time)."""
    fresh: list[Signal] = []
    for s in signals:
        key = (s.type, s.bar_time)
        if key not in known_keys:
            fresh.append(s)
    return fresh
