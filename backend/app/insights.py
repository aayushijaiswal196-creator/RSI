"""Rule-based commentary on current market posture.

The 'AI insights' layer doesn't need a model — Stoch RSI is well-defined
enough that a small ruleset gives useful, honest readings. Each insight
is one sentence so the UI stays readable.
"""
from __future__ import annotations

import math

import pandas as pd


def build_insight(df: pd.DataFrame, last_signal_type: str | None) -> str:
    if df.empty or "k" not in df.columns:
        return "Not enough data to assess momentum."

    valid = df.dropna(subset=["k"])
    if len(valid) < 5:
        return "Warming up indicators — wait for more bars."

    last = valid.iloc[-1]
    prev = valid.iloc[-2]
    k, d = float(last["k"]), float(last["d"]) if not math.isnan(last["d"]) else float(last["k"])
    prev_k = float(prev["k"])
    close = float(last["close"])
    ema_v = float(last["ema"]) if "ema" in valid.columns and not math.isnan(last["ema"]) else None

    notes: list[str] = []

    if k >= 90:
        notes.append("Deeply overbought — reversal risk is elevated")
    elif k <= 10:
        notes.append("Deeply oversold — bounce risk is elevated")
    elif k >= 80 and k < prev_k:
        notes.append("Momentum is rolling over from overbought")
    elif k <= 20 and k > prev_k:
        notes.append("Momentum is curling up from oversold")
    elif 40 <= k <= 60 and abs(k - prev_k) < 2:
        notes.append("Sideways market — avoid trading")

    if ema_v is not None:
        if close > ema_v * 1.002:
            notes.append("price is above the 200-EMA (trend bias up)")
        elif close < ema_v * 0.998:
            notes.append("price is below the 200-EMA (trend bias down)")
        else:
            notes.append("price is hugging the 200-EMA")

    spread = abs(k - d)
    if spread > 15 and k > d:
        notes.append("strong K>D bullish spread")
    elif spread > 15 and k < d:
        notes.append("strong K<D bearish spread")

    if last_signal_type == "BUY":
        notes.append("most recent setup was a BUY")
    elif last_signal_type == "SELL":
        notes.append("most recent setup was a SELL")

    if not notes:
        return "Neutral momentum — no clear edge right now."
    return " · ".join(notes).capitalize()
