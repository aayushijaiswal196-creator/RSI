"""Market-data adapters.

Routes a ticker to the right source:
- Anything ending with USDT/USDC/BUSD/BTC/ETH → Binance public REST
- Symbols starting with `binance:` are forced to Binance
- Everything else → Yahoo Finance via yfinance
- Convenient aliases for Indian indices (NIFTY, BANKNIFTY)
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import httpx
import pandas as pd
import yfinance as yf

# Map our internal interval label → (binance_interval, yfinance_interval, yfinance_period)
TIMEFRAME_MAP: dict[str, tuple[str, str, str]] = {
    "1m": ("1m", "1m", "7d"),
    "5m": ("5m", "5m", "60d"),
    "15m": ("15m", "15m", "60d"),
    "30m": ("30m", "30m", "60d"),
    "1h": ("1h", "60m", "730d"),
    "4h": ("4h", "60m", "730d"),  # yfinance has no 4h, fallback to 60m resampled
    "1d": ("1d", "1d", "5y"),
}

YF_ALIAS: dict[str, str] = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "DOW": "^DJI",
    "SPX": "^GSPC",
    "NASDAQ": "^IXIC",
}

CRYPTO_QUOTES = ("USDT", "USDC", "BUSD", "BTC", "ETH", "FDUSD")


def _is_binance(ticker: str) -> bool:
    t = ticker.upper()
    if t.startswith("BINANCE:"):
        return True
    return any(t.endswith(q) for q in CRYPTO_QUOTES)


def _binance_symbol(ticker: str) -> str:
    t = ticker.upper()
    return t.replace("BINANCE:", "")


def _yf_symbol(ticker: str) -> str:
    t = ticker.upper()
    return YF_ALIAS.get(t, ticker)


async def _fetch_binance(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": symbol, "interval": interval, "limit": min(limit, 1000)}
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.get(url, params=params)
        r.raise_for_status()
        rows = r.json()

    df = pd.DataFrame(
        rows,
        columns=[
            "open_time", "open", "high", "low", "close", "volume",
            "close_time", "qav", "trades", "tb_base", "tb_quote", "ignore",
        ],
    )
    df["time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)
    return df[["time", "open", "high", "low", "close", "volume"]].set_index("time")


def _fetch_yfinance_sync(symbol: str, interval: str, period: str) -> pd.DataFrame:
    df = yf.download(
        tickers=symbol,
        interval=interval,
        period=period,
        auto_adjust=False,
        progress=False,
        threads=False,
    )
    if df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    df = df[["open", "high", "low", "close", "volume"]].copy()
    df.index = pd.to_datetime(df.index, utc=True)
    df.index.name = "time"
    return df


async def _fetch_yfinance(symbol: str, interval: str, period: str) -> pd.DataFrame:
    return await asyncio.to_thread(_fetch_yfinance_sync, symbol, interval, period)


def _resample_to_4h(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    return df.resample("4h").agg(agg).dropna()


async def fetch_ohlcv(ticker: str, timeframe: str, lookback_bars: int = 500) -> pd.DataFrame:
    """Return OHLCV indexed by UTC datetime.

    Raises ValueError on unsupported timeframe or empty results.
    """
    if timeframe not in TIMEFRAME_MAP:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    binance_iv, yf_iv, yf_period = TIMEFRAME_MAP[timeframe]

    if _is_binance(ticker):
        df = await _fetch_binance(_binance_symbol(ticker), binance_iv, lookback_bars + 50)
    else:
        df = await _fetch_yfinance(_yf_symbol(ticker), yf_iv, yf_period)
        if timeframe == "4h" and not df.empty:
            df = _resample_to_4h(df)

    if df.empty:
        raise ValueError(f"No data returned for {ticker} @ {timeframe}")

    return df.tail(lookback_bars)


def latest_price_utc(df: pd.DataFrame) -> tuple[float, datetime]:
    last = df.iloc[-1]
    ts = df.index[-1]
    if ts.tzinfo is None:
        ts = ts.tz_localize(timezone.utc)
    return float(last["close"]), ts.to_pydatetime()
