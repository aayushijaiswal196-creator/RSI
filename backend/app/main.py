"""FastAPI entrypoint.

Run locally:
    uvicorn app.main:app --reload --port 8000

The websocket protocol:
    Client connects to /ws and sends one JSON `subscribe` message.
    Server then streams `snapshot` messages on every poll tick.
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import init_db
from .realtime import manager
from .router import router as api_router
from .schemas import StrategyConfig, SubscribeRequest
from . import symbols as symbols_mod

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    # Warm the symbol catalog so the first autosuggest request is instant.
    asyncio.create_task(symbols_mod.ensure_loaded())
    yield
    await manager.shutdown()


settings = get_settings()
app = FastAPI(title="RSI Strategy API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health() -> dict:
    return {"ok": True}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Subscribe to a ticker stream.

    First message must be `{"action":"subscribe","ticker":"BTCUSDT","timeframe":"5m","config":{...}}`.
    """
    sub = None
    try:
        # Accept happens inside manager.connect once we know the subscription.
        await ws.accept()
        raw = await ws.receive_text()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            await ws.send_text(json.dumps({"type": "error", "message": "invalid json"}))
            await ws.close()
            return

        if payload.get("action") != "subscribe":
            await ws.send_text(json.dumps({"type": "error", "message": "expected subscribe action"}))
            await ws.close()
            return

        try:
            req = SubscribeRequest(**{k: v for k, v in payload.items() if k != "action"})
        except Exception as exc:  # noqa: BLE001
            await ws.send_text(json.dumps({"type": "error", "message": f"bad subscription: {exc}"}))
            await ws.close()
            return

        # Re-use manager but skip its accept (already done). We pass the open ws.
        sub = await _attach(ws, req)

        # Hold the connection open until disconnect.
        while True:
            await ws.receive_text()  # ignore further client msgs (future: re-subscribe)
    except WebSocketDisconnect:
        pass
    finally:
        if sub is not None:
            await manager.disconnect(ws, sub)


async def _attach(ws: WebSocket, req: SubscribeRequest):
    """Attach an already-accepted websocket to the realtime manager."""
    cfg: StrategyConfig = req.config
    k = f"{req.ticker.upper()}|{req.timeframe}"
    async with manager._lock:  # noqa: SLF001 — internal coordination
        sub = manager.subs.get(k)
        if sub is None:
            from .realtime import Subscription
            import asyncio

            sub = Subscription(
                ticker=req.ticker.upper(), timeframe=req.timeframe, config=cfg,
                stop_loss_pct=req.stop_loss_pct, target_pct=req.target_pct,
            )
            manager.subs[k] = sub
            sub.task = asyncio.create_task(manager._run(sub))  # noqa: SLF001
        sub.clients.add(ws)
    if sub.last_payload:
        await manager._safe_send(ws, sub.last_payload)  # noqa: SLF001
    return sub
