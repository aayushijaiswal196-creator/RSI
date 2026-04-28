from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_serializer


def _to_utc_iso(dt: datetime | None) -> str | None:
    """Always emit ISO strings with explicit UTC offset.

    SQLite drops tzinfo on read for `DateTime(timezone=True)` columns, so
    naive datetimes from the DB get tagged UTC here before serialization.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


class StrategyConfig(BaseModel):
    rsi_length: int = 14
    stoch_length: int = 14
    k_smooth: int = 3
    d_smooth: int = 3
    overbought: float = 80.0
    oversold: float = 20.0
    lookback_extreme_bars: int = 3
    use_ema_filter: bool = True
    ema_length: int = 200
    use_volume_filter: bool = False
    volume_multiplier: float = 1.5
    volume_lookback: int = 20
    use_mtf_filter: bool = False
    mtf_higher_timeframe: str | None = None


class AnalyzeRequest(BaseModel):
    ticker: str
    timeframe: str = "5m"
    lookback_bars: int = 500
    config: StrategyConfig = Field(default_factory=StrategyConfig)


class Candle(BaseModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float

    @field_serializer("time")
    def _ser_dt(self, dt: datetime, _info):
        return _to_utc_iso(dt)


class IndicatorPoint(BaseModel):
    time: datetime
    k: float | None
    d: float | None
    ema: float | None

    @field_serializer("time")
    def _ser_dt(self, dt: datetime, _info):
        return _to_utc_iso(dt)


class SignalOut(BaseModel):
    type: str
    price: float
    bar_time: datetime
    k: float
    d: float
    strength: float
    note: str | None = None

    @field_serializer("bar_time")
    def _ser_dt(self, dt: datetime, _info):
        return _to_utc_iso(dt)


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticker: str
    timeframe: str
    side: str
    entry_price: float
    entry_time: datetime
    exit_price: float | None
    exit_time: datetime | None
    stop_loss: float | None
    target: float | None
    pnl: float | None
    pnl_pct: float | None
    status: str
    reason: str | None

    @field_serializer("entry_time", "exit_time")
    def _ser_dt(self, dt: datetime | None, _info):
        return _to_utc_iso(dt)


class AnalyzeResponse(BaseModel):
    ticker: str
    timeframe: str
    candles: list[Candle]
    indicators: list[IndicatorPoint]
    signals: list[SignalOut]
    last_signal: SignalOut | None
    last_signal_age_bars: int | None = None
    insight: str
    last_close: float
    ema_last: float | None
    disclaimer: str = "This is not financial advice. For educational purposes only."


class SubscribeRequest(BaseModel):
    ticker: str
    timeframe: str = "5m"
    config: StrategyConfig = Field(default_factory=StrategyConfig)
    stop_loss_pct: float | None = None
    target_pct: float | None = None
