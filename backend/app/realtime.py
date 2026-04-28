"""Real-time engine.

A `Subscription` represents one ticker/timeframe being watched. A
background task polls market data on `poll_interval_seconds`, runs the
strategy, persists new signals, opens/closes trades, and broadcasts the
deltas to all WebSocket clients subscribed to the same key.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from fastapi import WebSocket
from sqlalchemy import select

from .config import get_settings
from .data_provider import fetch_ohlcv
from .database import SessionLocal
from .indicators import stoch_rsi
from .insights import build_insight
from .models import SignalRecord, Trade
from .schemas import StrategyConfig
from .strategy import bar_close_time, compute_indicators, generate_signals, htf_trend_from_k

log = logging.getLogger(__name__)


def _key(ticker: str, timeframe: str) -> str:
    return f"{ticker.upper()}|{timeframe}"


@dataclass
class Subscription:
    ticker: str
    timeframe: str
    config: StrategyConfig
    stop_loss_pct: float | None = None
    target_pct: float | None = None
    clients: set[WebSocket] = field(default_factory=set)
    known_signals: set[tuple[str, datetime]] = field(default_factory=set)
    task: asyncio.Task | None = None
    last_payload: dict[str, Any] | None = None


class RealtimeManager:
    def __init__(self) -> None:
        self.subs: dict[str, Subscription] = {}
        self._lock = asyncio.Lock()
        self.settings = get_settings()

    async def connect(
        self,
        ws: WebSocket,
        ticker: str,
        timeframe: str,
        config: StrategyConfig,
        stop_loss_pct: float | None,
        target_pct: float | None,
    ) -> Subscription:
        await ws.accept()
        k = _key(ticker, timeframe)
        async with self._lock:
            sub = self.subs.get(k)
            if sub is None:
                sub = Subscription(
                    ticker=ticker.upper(),
                    timeframe=timeframe,
                    config=config,
                    stop_loss_pct=stop_loss_pct,
                    target_pct=target_pct,
                )
                self.subs[k] = sub
                sub.task = asyncio.create_task(self._run(sub))
            sub.clients.add(ws)
        if sub.last_payload:
            await self._safe_send(ws, sub.last_payload)
        return sub

    async def disconnect(self, ws: WebSocket, sub: Subscription) -> None:
        async with self._lock:
            sub.clients.discard(ws)
            if not sub.clients and sub.task:
                sub.task.cancel()
                self.subs.pop(_key(sub.ticker, sub.timeframe), None)

    async def shutdown(self) -> None:
        async with self._lock:
            for sub in self.subs.values():
                if sub.task:
                    sub.task.cancel()
            self.subs.clear()

    @staticmethod
    async def _safe_send(ws: WebSocket, payload: dict[str, Any]) -> None:
        try:
            await ws.send_text(json.dumps(payload, default=str))
        except Exception:  # noqa: BLE001
            pass

    async def _broadcast(self, sub: Subscription, payload: dict[str, Any]) -> None:
        sub.last_payload = payload
        for ws in list(sub.clients):
            await self._safe_send(ws, payload)

    async def _run(self, sub: Subscription) -> None:
        log.info("Realtime loop start: %s %s", sub.ticker, sub.timeframe)
        try:
            while True:
                try:
                    await self._tick(sub)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    log.exception("tick error for %s %s: %s", sub.ticker, sub.timeframe, exc)
                    await self._broadcast(sub, {"type": "error", "message": str(exc)})
                await asyncio.sleep(self.settings.poll_interval_seconds)
        except asyncio.CancelledError:
            log.info("Realtime loop stop: %s %s", sub.ticker, sub.timeframe)
            raise

    async def _tick(self, sub: Subscription) -> None:
        df = await fetch_ohlcv(sub.ticker, sub.timeframe, self.settings.default_lookback_bars)
        df_ind = compute_indicators(df, sub.config)

        htf_trend: str | None = None
        if sub.config.use_mtf_filter and sub.config.mtf_higher_timeframe:
            try:
                htf_df = await fetch_ohlcv(sub.ticker, sub.config.mtf_higher_timeframe, 200)
                k_htf, _ = stoch_rsi(
                    htf_df["close"], sub.config.rsi_length, sub.config.stoch_length,
                    sub.config.k_smooth, sub.config.d_smooth,
                )
                htf_trend = htf_trend_from_k(k_htf)
            except Exception:  # noqa: BLE001
                htf_trend = None

        signals, closed = generate_signals(df_ind, sub.config, sub.timeframe, htf_trend)

        # Persist newly observed signals + manage trade state.
        new_signals: list[SignalRecord] = []
        async with SessionLocal() as session:
            existing = await session.execute(
                select(SignalRecord.type, SignalRecord.bar_time).where(
                    SignalRecord.ticker == sub.ticker,
                    SignalRecord.timeframe == sub.timeframe,
                )
            )
            sub.known_signals = {(t, _ensure_utc(bt)) for t, bt in existing.all()}

            for s in signals:
                key = (s.type, _ensure_utc(s.bar_time))
                if key in sub.known_signals:
                    continue
                rec = SignalRecord(
                    ticker=sub.ticker, timeframe=sub.timeframe, type=s.type,
                    price=s.price, bar_time=_ensure_utc(s.bar_time),
                    k=s.k, d=s.d, strength=s.strength, note=s.note,
                )
                session.add(rec)
                new_signals.append(rec)
                sub.known_signals.add(key)
                await _apply_to_trades(session, sub, s)

            await _check_sl_tp(session, sub, closed)
            await session.commit()

        payload = await self._build_payload(sub, df_ind, closed, htf_trend)
        await self._broadcast(sub, payload)

    async def _build_payload(
        self,
        sub: Subscription,
        df_ind: pd.DataFrame,
        closed: pd.DataFrame,
        htf_trend: str | None,
    ) -> dict[str, Any]:
        async with SessionLocal() as session:
            sigs = (
                await session.execute(
                    select(SignalRecord)
                    .where(SignalRecord.ticker == sub.ticker, SignalRecord.timeframe == sub.timeframe)
                    .order_by(SignalRecord.bar_time.desc())
                    .limit(50)
                )
            ).scalars().all()
            trades = (
                await session.execute(
                    select(Trade)
                    .where(Trade.ticker == sub.ticker, Trade.timeframe == sub.timeframe)
                    .order_by(Trade.id.desc())
                    .limit(50)
                )
            ).scalars().all()

        last_signal_type = sigs[0].type if sigs else None
        insight = build_insight(closed, last_signal_type)
        age_bars: int | None = None
        if sigs and not closed.empty:
            try:
                idx = closed.index.get_indexer([sigs[0].bar_time], method="nearest")[0]
                age_bars = max(0, len(closed) - 1 - int(idx))
            except Exception:  # noqa: BLE001
                age_bars = None

        # Tail the last 250 bars to keep payload small.
        tail = df_ind.tail(250)
        candles = [
            {
                "time": t.isoformat(),
                "open": float(r["open"]), "high": float(r["high"]),
                "low": float(r["low"]), "close": float(r["close"]),
                "volume": float(r["volume"]),
            }
            for t, r in tail.iterrows()
        ]
        indicators = [
            {
                "time": t.isoformat(),
                "k": _none_if_nan(r.get("k")),
                "d": _none_if_nan(r.get("d")),
                "ema": _none_if_nan(r.get("ema")),
            }
            for t, r in tail.iterrows()
        ]

        return {
            "type": "snapshot",
            "ticker": sub.ticker,
            "timeframe": sub.timeframe,
            "candles": candles,
            "indicators": indicators,
            "signals": [
                {
                    "type": s.type, "price": s.price,
                    "bar_time": s.bar_time.isoformat(),
                    "k": s.k, "d": s.d, "strength": s.strength, "note": s.note,
                }
                for s in sigs
            ],
            "last_signal_age_bars": age_bars,
            "trades": [_trade_dict(t) for t in trades],
            "insight": insight,
            "htf_trend": htf_trend,
            "last_close": float(tail["close"].iloc[-1]) if not tail.empty else None,
            "ema_last": _none_if_nan(tail["ema"].iloc[-1]) if "ema" in tail.columns and not tail.empty else None,
            "disclaimer": "This is not financial advice. For educational purposes only.",
            "ts": datetime.now(timezone.utc).isoformat(),
        }


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _none_if_nan(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN check
        return None
    return f


def _trade_dict(t: Trade) -> dict[str, Any]:
    return {
        "id": t.id,
        "ticker": t.ticker, "timeframe": t.timeframe, "side": t.side,
        "entry_price": t.entry_price,
        "entry_time": t.entry_time.isoformat() if t.entry_time else None,
        "exit_price": t.exit_price,
        "exit_time": t.exit_time.isoformat() if t.exit_time else None,
        "stop_loss": t.stop_loss, "target": t.target,
        "pnl": t.pnl, "pnl_pct": t.pnl_pct,
        "status": t.status, "reason": t.reason,
    }


async def _apply_to_trades(session, sub: Subscription, sig) -> None:
    """Translate a signal into trade lifecycle events.

    BUY/SELL open a new trade if no trade is currently OPEN.
    EXIT_BUY closes an OPEN BUY; EXIT_SELL closes an OPEN SELL.
    """
    bar_time = _ensure_utc(sig.bar_time)
    open_trade = (
        await session.execute(
            select(Trade).where(
                Trade.ticker == sub.ticker,
                Trade.timeframe == sub.timeframe,
                Trade.status == "OPEN",
            )
        )
    ).scalar_one_or_none()

    # Trade execution happens at the bar's close, not its open. This makes
    # entry/exit timestamps reflect when the signal could actually be acted on.
    exec_time = _ensure_utc(bar_close_time(bar_time, sub.timeframe))

    if sig.type in ("BUY", "SELL"):
        if open_trade is not None:
            return  # one-trade-at-a-time rule
        sl = None
        tgt = None
        if sub.stop_loss_pct is not None:
            sl = sig.price * (1 - sub.stop_loss_pct / 100) if sig.type == "BUY" else sig.price * (1 + sub.stop_loss_pct / 100)
        if sub.target_pct is not None:
            tgt = sig.price * (1 + sub.target_pct / 100) if sig.type == "BUY" else sig.price * (1 - sub.target_pct / 100)
        trade = Trade(
            ticker=sub.ticker, timeframe=sub.timeframe, side=sig.type,
            entry_price=sig.price, entry_time=exec_time,
            stop_loss=sl, target=tgt, status="OPEN",
        )
        session.add(trade)
        return

    if sig.type == "EXIT_BUY" and open_trade and open_trade.side == "BUY":
        _close_trade(open_trade, sig.price, exec_time, "exit signal")
    elif sig.type == "EXIT_SELL" and open_trade and open_trade.side == "SELL":
        _close_trade(open_trade, sig.price, exec_time, "exit signal")


async def _check_sl_tp(session, sub: Subscription, closed: pd.DataFrame) -> None:
    """Close the open trade if a bar after entry touched SL or TP.

    Uses bar high/low so an intra-bar wick that hit the stop counts even if
    the close didn't. SL takes priority over TP when both are touched in the
    same bar (conservative).
    """
    if closed.empty:
        return
    open_trade = (
        await session.execute(
            select(Trade).where(
                Trade.ticker == sub.ticker,
                Trade.timeframe == sub.timeframe,
                Trade.status == "OPEN",
            )
        )
    ).scalar_one_or_none()
    if open_trade is None or (open_trade.stop_loss is None and open_trade.target is None):
        return

    entry_time = _ensure_utc(open_trade.entry_time)
    after = closed[closed.index > entry_time]
    if after.empty:
        return

    sl, tgt = open_trade.stop_loss, open_trade.target
    for bar_time, row in after.iterrows():
        high, low = float(row["high"]), float(row["low"])
        bt = bar_time.to_pydatetime() if hasattr(bar_time, "to_pydatetime") else bar_time
        # Use bar close time — we only know the SL/TP was touched somewhere
        # within the bar, and bar close is the conservative reference point.
        bt_close = _ensure_utc(bar_close_time(bt, sub.timeframe))
        if open_trade.side == "BUY":
            if sl is not None and low <= sl:
                _close_trade(open_trade, sl, bt_close, "stop-loss hit")
                return
            if tgt is not None and high >= tgt:
                _close_trade(open_trade, tgt, bt_close, "target hit")
                return
        else:  # SELL / short
            if sl is not None and high >= sl:
                _close_trade(open_trade, sl, bt_close, "stop-loss hit")
                return
            if tgt is not None and low <= tgt:
                _close_trade(open_trade, tgt, bt_close, "target hit")
                return


def _close_trade(trade: Trade, exit_price: float, exit_time: datetime, reason: str) -> None:
    trade.exit_price = exit_price
    trade.exit_time = exit_time
    trade.status = "CLOSED"
    trade.reason = reason
    if trade.side == "BUY":
        trade.pnl = exit_price - trade.entry_price
    else:
        trade.pnl = trade.entry_price - exit_price
    trade.pnl_pct = (trade.pnl / trade.entry_price) * 100 if trade.entry_price else 0.0


manager = RealtimeManager()
