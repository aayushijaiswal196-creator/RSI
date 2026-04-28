# RSI Strategy Dashboard

A production-ready, full-stack trading dashboard that generates BUY/SELL signals from a **Stochastic RSI** strategy with slope confirmation, plus optional EMA-200 trend, volume, and multi-timeframe filters.

> ⚠️ **Disclaimer — this is not financial advice.** Educational use only. Past performance does not guarantee future results.

---

## Features

- **Stochastic RSI** (RSI 14, Stoch 14, K=3 SMA, D=3 SMA) — signals only on **closed bars**, so they never repaint.
- **Signal rules**
  - BUY: K was below 20 within the last 3 bars **and** K is now turning up.
  - SELL: K was above 80 within the last 3 bars **and** K is now turning down.
  - EXIT BUY when K crosses above 80; EXIT SELL when K crosses below 20.
- **Filters** (toggle from the UI)
  - EMA 200 trend (BUY only above EMA, SELL only below).
  - Volume confirmation (current volume > 1.5× SMA20).
  - Multi-timeframe — confirms with a higher timeframe of your choice.
- **Trade lifecycle**
  - One open trade at a time.
  - Optional stop-loss / target percentages.
  - Real-time PnL, win rate, totals.
- **Rule-based AI insights** — short, honest commentary on momentum and trend posture.
- **Chart** — TradingView's `lightweight-charts` with synced candle + Stoch RSI panes and signal markers.
- **Real-time** — WebSocket stream backed by an async polling engine.
- **Data sources** — Binance public REST for crypto (`*USDT`, `*USDC`, …) and Yahoo Finance for stocks/indices (incl. `NIFTY`, `BANKNIFTY`).

---

## Architecture

```
┌──────────────┐    REST /api/* + WS /ws    ┌────────────────────┐
│  React (Vite)│ <────────────────────────> │ FastAPI (Python)   │
│  dashboard   │                            │  ├─ strategy/sig.  │
└──────────────┘                            │  ├─ indicators     │
                                            │  ├─ data adapters  │
                                            │  └─ realtime loop  │
                                            └────────┬───────────┘
                                                     │
                                          ┌──────────▼──────────┐
                                          │ SQLite (SQLAlchemy) │
                                          └─────────────────────┘
```

Code layout:

```
backend/
  app/
    main.py            FastAPI app, CORS, WS endpoint
    config.py          pydantic-settings
    database.py        async SQLAlchemy engine
    models.py          Trade, SignalRecord
    schemas.py         pydantic DTOs
    indicators.py      RSI, Stoch RSI, EMA, volume SMA
    strategy.py        Signal generation engine
    data_provider.py   Binance + yfinance adapters
    insights.py        Rule-based commentary
    realtime.py        WS subscription + polling loop
    router.py          REST endpoints
  requirements.txt
  .env.example

frontend/
  src/
    App.jsx
    api.js
    components/
      Controls.jsx
      ChartPanel.jsx
      SignalPanel.jsx
      TradeHistory.jsx
      Insights.jsx
    styles.css
  index.html
  package.json
  vite.config.js
```

---

## Quick start (local dev)

### Prerequisites
- Python 3.11+
- Node.js 18+ and npm

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # then edit if you like

uvicorn app.main:app --reload --port 8000
```

Backend is now at `http://localhost:8000`. Open `http://localhost:8000/docs` for the auto-generated Swagger UI.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/ws` to the backend, so no CORS configuration is needed in dev.

---

## Using the dashboard

1. **Enter a ticker.**
   - Crypto (Binance): `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, …
   - Stocks (Yahoo Finance): `AAPL`, `MSFT`, `RELIANCE.NS`, …
   - Indian indices: `NIFTY`, `BANKNIFTY`, `SENSEX` (auto-mapped).
2. **Pick a timeframe** (`1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`).
3. **Toggle filters** — EMA200, volume, multi-timeframe.
4. Click **Run analysis** for a one-shot result, or **Start live feed** for a streaming WebSocket subscription.

The live feed:
- polls market data every `POLL_INTERVAL_SECONDS` (default 30 s),
- recomputes indicators on **closed** bars only,
- persists newly seen signals and updates open/closed trades,
- broadcasts a fresh `snapshot` to every subscribed client.

---

## API reference

### `POST /api/analyze`
One-shot analysis. Body:

```json
{
  "ticker": "BTCUSDT",
  "timeframe": "5m",
  "lookback_bars": 500,
  "config": {
    "rsi_length": 14, "stoch_length": 14, "k_smooth": 3, "d_smooth": 3,
    "overbought": 80, "oversold": 20, "lookback_extreme_bars": 3,
    "use_ema_filter": true, "ema_length": 200,
    "use_volume_filter": false, "volume_multiplier": 1.5, "volume_lookback": 20,
    "use_mtf_filter": false, "mtf_higher_timeframe": "15m"
  }
}
```

Returns candles, indicator series, signals, the most recent signal, an insight string, the disclaimer, and last-bar context.

### `GET /api/trades?ticker=&timeframe=&status=&limit=`
Paged trade history.

### `GET /api/signals?ticker=&timeframe=&limit=`
Recent signal events.

### `GET /api/pnl-summary?ticker=`
Aggregate stats: total trades, open/closed counts, win rate, total PnL.

### `WebSocket /ws`
First client message:

```json
{
  "action": "subscribe",
  "ticker": "BTCUSDT",
  "timeframe": "5m",
  "config": { ... },
  "stop_loss_pct": 1.0,
  "target_pct": 2.0
}
```

Server then streams `{"type":"snapshot", ...}` messages on every poll tick.

---

## Production deployment

### Build the frontend
```bash
cd frontend
npm run build
# output in frontend/dist/
```

### Run the backend with Uvicorn / Gunicorn
```bash
cd backend
pip install -r requirements.txt gunicorn
gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 2 --bind 0.0.0.0:8000
```

### Reverse proxy (Nginx sketch)
```nginx
server {
  listen 80;
  server_name yourapp.example.com;

  root /var/www/rsi-strategy/frontend/dist;
  index index.html;

  location /api/ { proxy_pass http://127.0.0.1:8000; }
  location /ws   {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 3600s;
  }
  location / { try_files $uri /index.html; }
}
```

### Docker (optional)
You can wrap each service in a Dockerfile (`python:3.12-slim` for backend, `node:20-alpine` for the frontend build, then serve `dist/` from any static host or Nginx). The application has no required secrets — just point `DATABASE_URL` at your DB and configure `ALLOW_ORIGINS`.

For Postgres in production, change `DATABASE_URL` in `.env` to e.g. `postgresql+asyncpg://user:pass@host/db` and `pip install asyncpg`.

---

## Configuration (`backend/.env`)

| Variable                 | Default                                              | Notes                                          |
|--------------------------|------------------------------------------------------|------------------------------------------------|
| `DATABASE_URL`           | `sqlite+aiosqlite:///./trading.db`                   | Any async SQLAlchemy URL                       |
| `POLL_INTERVAL_SECONDS`  | `30`                                                 | How often the live engine refreshes data       |
| `DEFAULT_LOOKBACK_BARS`  | `500`                                                | Bars fetched per tick                          |
| `ALLOW_ORIGINS`          | `http://localhost:5173,http://127.0.0.1:5173`        | Comma-separated CORS allowlist                 |

---

## Implementation notes

- **No repainting.** `strategy.py::_drop_partial_last_bar` removes the in-progress candle before the rules run, so a signal at bar `t` is fixed forever.
- **No duplicate signals.** Each persisted signal is keyed on `(type, bar_time)`; the realtime loop dedupes against the DB on every tick.
- **One trade at a time.** The strategy maintains an internal position state during backtest-style scans, and `realtime.py::_apply_to_trades` enforces the same rule against the DB before opening a new trade.
- **Indicator math is pandas-only.** TA-Lib is intentionally avoided so installation is painless on every OS.
- **AI insights** are deliberately rule-based — no LLM call, no inference latency, no per-request cost.

---

## License

MIT (or your choice — adjust before publishing).
