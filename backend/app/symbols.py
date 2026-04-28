"""Symbol catalog for the autosuggest dropdown.

Loads Binance's USDT spot pairs once at startup, plus a curated list of
popular stocks and indices. Fuzzy matching is just substring + prefix
ranking — fine for a few thousand entries.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Symbol:
    symbol: str       # what the user types / what we send to data_provider
    name: str         # human-readable label
    exchange: str     # BINANCE, NSE, NASDAQ, NYSE, BSE, INDEX
    type: str         # crypto | stock | index


# Curated stocks / indices. Symbol is what data_provider expects.
CURATED: list[Symbol] = [
    # US stocks
    Symbol("AAPL", "Apple Inc.", "NASDAQ", "stock"),
    Symbol("MSFT", "Microsoft Corp.", "NASDAQ", "stock"),
    Symbol("GOOGL", "Alphabet Inc. Class A", "NASDAQ", "stock"),
    Symbol("AMZN", "Amazon.com Inc.", "NASDAQ", "stock"),
    Symbol("META", "Meta Platforms", "NASDAQ", "stock"),
    Symbol("NVDA", "NVIDIA Corp.", "NASDAQ", "stock"),
    Symbol("TSLA", "Tesla Inc.", "NASDAQ", "stock"),
    Symbol("NFLX", "Netflix Inc.", "NASDAQ", "stock"),
    Symbol("AMD", "Advanced Micro Devices", "NASDAQ", "stock"),
    Symbol("INTC", "Intel Corp.", "NASDAQ", "stock"),
    Symbol("JPM", "JPMorgan Chase", "NYSE", "stock"),
    Symbol("BAC", "Bank of America", "NYSE", "stock"),
    Symbol("V", "Visa Inc.", "NYSE", "stock"),
    Symbol("MA", "Mastercard Inc.", "NYSE", "stock"),
    Symbol("DIS", "Walt Disney Co.", "NYSE", "stock"),
    Symbol("KO", "Coca-Cola Co.", "NYSE", "stock"),
    Symbol("WMT", "Walmart Inc.", "NYSE", "stock"),
    # Indian
    Symbol("NIFTY", "NIFTY 50 Index", "INDEX", "index"),
    Symbol("BANKNIFTY", "Nifty Bank Index", "INDEX", "index"),
    Symbol("SENSEX", "BSE Sensex", "INDEX", "index"),
    Symbol("RELIANCE.NS", "Reliance Industries", "NSE", "stock"),
    Symbol("TCS.NS", "Tata Consultancy Services", "NSE", "stock"),
    Symbol("HDFCBANK.NS", "HDFC Bank", "NSE", "stock"),
    Symbol("INFY.NS", "Infosys", "NSE", "stock"),
    Symbol("ICICIBANK.NS", "ICICI Bank", "NSE", "stock"),
    Symbol("SBIN.NS", "State Bank of India", "NSE", "stock"),
    Symbol("ITC.NS", "ITC Ltd.", "NSE", "stock"),
    Symbol("LT.NS", "Larsen & Toubro", "NSE", "stock"),
    Symbol("AXISBANK.NS", "Axis Bank", "NSE", "stock"),
    Symbol("BHARTIARTL.NS", "Bharti Airtel", "NSE", "stock"),
    Symbol("KOTAKBANK.NS", "Kotak Mahindra Bank", "NSE", "stock"),
    Symbol("WIPRO.NS", "Wipro", "NSE", "stock"),
    Symbol("MARUTI.NS", "Maruti Suzuki", "NSE", "stock"),
    Symbol("TATAMOTORS.NS", "Tata Motors", "NSE", "stock"),
    Symbol("HINDUNILVR.NS", "Hindustan Unilever", "NSE", "stock"),
    Symbol("ADANIENT.NS", "Adani Enterprises", "NSE", "stock"),
    # Global indices
    Symbol("DOW", "Dow Jones Industrial Average", "INDEX", "index"),
    Symbol("SPX", "S&P 500", "INDEX", "index"),
    Symbol("NASDAQ", "Nasdaq Composite", "INDEX", "index"),
]


_CATALOG: list[Symbol] = list(CURATED)
_LOADED = False


async def load_binance_symbols() -> list[Symbol]:
    """Pull the public Binance spot symbols once."""
    url = "https://api.binance.com/api/v3/exchangeInfo"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("Binance exchangeInfo fetch failed: %s", exc)
        return []

    out: list[Symbol] = []
    for s in data.get("symbols", []):
        if s.get("status") != "TRADING":
            continue
        # Limit to common quote assets to keep the list useful.
        quote = s.get("quoteAsset", "")
        if quote not in ("USDT", "USDC", "BTC", "ETH", "FDUSD"):
            continue
        sym = s.get("symbol")
        base = s.get("baseAsset", "")
        if not sym:
            continue
        out.append(Symbol(sym, f"{base}/{quote}", "BINANCE", "crypto"))
    return out


async def ensure_loaded() -> None:
    global _LOADED
    if _LOADED:
        return
    binance = await load_binance_symbols()
    _CATALOG.extend(binance)
    _LOADED = True
    log.info("Symbol catalog loaded: %d entries", len(_CATALOG))


def _score(query: str, sym: Symbol) -> int:
    """Higher is better. 0 means no match (filtered out)."""
    q = query.upper()
    s = sym.symbol.upper()
    n = sym.name.upper()
    if s == q:
        return 1000
    if s.startswith(q):
        return 500 - (len(s) - len(q))
    if q in s:
        return 300 - s.index(q)
    if n.startswith(q):
        return 200 - (len(n) - len(q))
    if q in n:
        return 100 - n.index(q)
    return 0


def search(query: str, limit: int = 10) -> list[Symbol]:
    if not query or not query.strip():
        # Empty query → first N curated entries.
        return CURATED[:limit]
    scored: list[tuple[int, Symbol]] = []
    for sym in _CATALOG:
        s = _score(query.strip(), sym)
        if s > 0:
            scored.append((s, sym))
    scored.sort(key=lambda x: (-x[0], len(x[1].symbol)))
    return [s for _, s in scored[:limit]]
