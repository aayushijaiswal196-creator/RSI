"""REST endpoints (analyze, history, trades)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .data_provider import fetch_ohlcv
from .database import get_session
from .indicators import stoch_rsi
from .insights import build_insight
from .models import SignalRecord, Trade
from .schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    Candle,
    IndicatorPoint,
    SignalOut,
    TradeOut,
)
from .strategy import compute_indicators, generate_signals, htf_trend_from_k
from . import symbols as symbols_mod

router = APIRouter(prefix="/api", tags=["api"])


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    try:
        df = await fetch_ohlcv(req.ticker, req.timeframe, req.lookback_bars)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"upstream error: {e}")

    df_ind = compute_indicators(df, req.config)

    htf_trend: str | None = None
    if req.config.use_mtf_filter and req.config.mtf_higher_timeframe:
        try:
            htf_df = await fetch_ohlcv(req.ticker, req.config.mtf_higher_timeframe, 200)
            k_htf, _ = stoch_rsi(
                htf_df["close"], req.config.rsi_length, req.config.stoch_length,
                req.config.k_smooth, req.config.d_smooth,
            )
            htf_trend = htf_trend_from_k(k_htf)
        except Exception:  # noqa: BLE001
            htf_trend = None

    signals, closed = generate_signals(df_ind, req.config, req.timeframe, htf_trend)

    tail = df_ind.tail(250)
    candles = [
        Candle(time=t.to_pydatetime(), open=float(r["open"]), high=float(r["high"]),
               low=float(r["low"]), close=float(r["close"]), volume=float(r["volume"]))
        for t, r in tail.iterrows()
    ]
    indicators = [
        IndicatorPoint(
            time=t.to_pydatetime(),
            k=_nan_to_none(r.get("k")),
            d=_nan_to_none(r.get("d")),
            ema=_nan_to_none(r.get("ema")),
        )
        for t, r in tail.iterrows()
    ]
    sig_out = [
        SignalOut(type=s.type, price=s.price, bar_time=s.bar_time, k=s.k, d=s.d,
                  strength=s.strength, note=s.note)
        for s in signals[-50:]
    ]
    last_signal = sig_out[-1] if sig_out else None
    age_bars: int | None = None
    if last_signal is not None and not closed.empty:
        # How many closed bars ago was this signal? 0 = current bar.
        try:
            sig_ts = last_signal.bar_time
            idx = closed.index.get_indexer([sig_ts], method="nearest")[0]
            age_bars = max(0, len(closed) - 1 - int(idx))
        except Exception:  # noqa: BLE001
            age_bars = None
    insight = build_insight(closed, last_signal.type if last_signal else None)
    last_close = float(tail["close"].iloc[-1]) if not tail.empty else 0.0
    ema_last = _nan_to_none(tail["ema"].iloc[-1]) if "ema" in tail.columns and not tail.empty else None

    return AnalyzeResponse(
        ticker=req.ticker.upper(),
        timeframe=req.timeframe,
        candles=candles,
        indicators=indicators,
        signals=sig_out,
        last_signal=last_signal,
        last_signal_age_bars=age_bars,
        insight=insight,
        last_close=last_close,
        ema_last=ema_last,
    )


@router.get("/trades", response_model=list[TradeOut])
async def list_trades(
    session: Annotated[AsyncSession, Depends(get_session)],
    ticker: str | None = None,
    timeframe: str | None = None,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[TradeOut]:
    stmt = select(Trade)
    if ticker:
        stmt = stmt.where(Trade.ticker == ticker.upper())
    if timeframe:
        stmt = stmt.where(Trade.timeframe == timeframe)
    if status:
        stmt = stmt.where(Trade.status == status.upper())
    stmt = stmt.order_by(Trade.id.desc()).limit(limit)
    rows = (await session.execute(stmt)).scalars().all()
    return [TradeOut.model_validate(t) for t in rows]


@router.get("/signals", response_model=list[SignalOut])
async def list_signals(
    session: Annotated[AsyncSession, Depends(get_session)],
    ticker: str | None = None,
    timeframe: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[SignalOut]:
    stmt = select(SignalRecord)
    if ticker:
        stmt = stmt.where(SignalRecord.ticker == ticker.upper())
    if timeframe:
        stmt = stmt.where(SignalRecord.timeframe == timeframe)
    stmt = stmt.order_by(SignalRecord.bar_time.desc()).limit(limit)
    rows = (await session.execute(stmt)).scalars().all()
    return [
        SignalOut(type=s.type, price=s.price, bar_time=s.bar_time, k=s.k, d=s.d,
                  strength=s.strength, note=s.note)
        for s in rows
    ]


@router.get("/pnl-summary")
async def pnl_summary(
    session: Annotated[AsyncSession, Depends(get_session)],
    ticker: str | None = None,
) -> dict:
    stmt = select(Trade)
    if ticker:
        stmt = stmt.where(Trade.ticker == ticker.upper())
    rows = (await session.execute(stmt)).scalars().all()
    closed = [t for t in rows if t.status == "CLOSED" and t.pnl is not None]
    wins = [t for t in closed if (t.pnl or 0) > 0]
    losses = [t for t in closed if (t.pnl or 0) <= 0]
    total = sum(t.pnl or 0 for t in closed)
    return {
        "total_trades": len(rows),
        "open_trades": len([t for t in rows if t.status == "OPEN"]),
        "closed_trades": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": (len(wins) / len(closed) * 100) if closed else 0.0,
        "total_pnl": total,
        "avg_pnl_pct": (sum(t.pnl_pct or 0 for t in closed) / len(closed)) if closed else 0.0,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/symbols/search")
async def search_symbols(q: str = "", limit: int = Query(10, ge=1, le=50)) -> list[dict]:
    await symbols_mod.ensure_loaded()
    results = symbols_mod.search(q, limit=limit)
    return [
        {"symbol": s.symbol, "name": s.name, "exchange": s.exchange, "type": s.type}
        for s in results
    ]


def _nan_to_none(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:
        return None
    return f
