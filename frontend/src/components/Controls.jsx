import React from 'react'
import TickerAutocomplete from './TickerAutocomplete.jsx'

const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '4h', '1d']

export default function Controls({ state, setState, onApply, onLive, isLive, loading }) {
  const update = (patch) => setState({ ...state, ...patch })
  const updateConfig = (patch) => setState({ ...state, config: { ...state.config, ...patch } })

  return (
    <div className="panel controls">
      <h2>Controls</h2>
      <div className="row">
        <div style={{ flex: 1 }}>
          <label>Ticker</label>
          <TickerAutocomplete
            value={state.ticker}
            onChange={(v) => update({ ticker: v })}
            placeholder="BTCUSDT, AAPL, NIFTY"
          />
        </div>
      </div>
      <div className="row">
        <div style={{ flex: 1 }}>
          <label>Timeframe</label>
          <select value={state.timeframe} onChange={(e) => update({ timeframe: e.target.value })}>
            {TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <label>Lookback bars</label>
          <input
            type="number"
            value={state.lookback_bars}
            min={100}
            max={1000}
            onChange={(e) => update({ lookback_bars: Number(e.target.value) })}
          />
        </div>
      </div>

      <div className="toggle">
        <span>EMA 200 trend filter</span>
        <input
          type="checkbox"
          checked={state.config.use_ema_filter}
          onChange={(e) => updateConfig({ use_ema_filter: e.target.checked })}
        />
      </div>
      <div className="toggle">
        <span>Volume confirmation (1.5×)</span>
        <input
          type="checkbox"
          checked={state.config.use_volume_filter}
          onChange={(e) => updateConfig({ use_volume_filter: e.target.checked })}
        />
      </div>
      <div className="toggle">
        <span>Multi-timeframe confirm</span>
        <input
          type="checkbox"
          checked={state.config.use_mtf_filter}
          onChange={(e) => updateConfig({ use_mtf_filter: e.target.checked })}
        />
      </div>

      {state.config.use_mtf_filter && (
        <div className="row">
          <div style={{ flex: 1 }}>
            <label>Higher timeframe</label>
            <select
              value={state.config.mtf_higher_timeframe || ''}
              onChange={(e) => updateConfig({ mtf_higher_timeframe: e.target.value || null })}
            >
              <option value="">-- pick --</option>
              {TIMEFRAMES.map((tf) => <option key={tf} value={tf}>{tf}</option>)}
            </select>
          </div>
        </div>
      )}

      <div className="row" style={{ marginTop: 8 }}>
        <div style={{ flex: 1 }}>
          <label>Starting capital</label>
          <input
            type="number"
            value={state.starting_capital}
            min={1}
            step="100"
            onChange={(e) => {
              const v = Number(e.target.value) || 0
              localStorage.setItem('starting_capital', String(v))
              update({ starting_capital: v })
            }}
          />
        </div>
      </div>

      <div className="row" style={{ marginTop: 8 }}>
        <div style={{ flex: 1 }}>
          <label>Stop-loss %</label>
          <input
            type="number"
            value={state.stop_loss_pct ?? ''}
            placeholder="optional"
            step="0.1"
            onChange={(e) => update({ stop_loss_pct: e.target.value === '' ? null : Number(e.target.value) })}
          />
        </div>
        <div style={{ flex: 1 }}>
          <label>Target %</label>
          <input
            type="number"
            value={state.target_pct ?? ''}
            placeholder="optional"
            step="0.1"
            onChange={(e) => update({ target_pct: e.target.value === '' ? null : Number(e.target.value) })}
          />
        </div>
      </div>

      <div style={{ fontSize: 11, color: 'var(--fg-dim)', marginTop: 6, lineHeight: 1.4 }}>
        Stop-loss is applied as % below entry (BUY) or above entry (SELL). With 100% allocation,
        the default 2% caps loss at ~2% of capital. Only one trade is open at a time per ticker.
      </div>

      <button className="btn" onClick={onApply} disabled={loading || !state.ticker}>
        {loading ? 'Loading…' : 'Run analysis'}
      </button>
      <button
        className="btn"
        style={{ background: isLive ? '#444' : 'var(--buy)', marginTop: 6 }}
        onClick={onLive}
        disabled={!state.ticker}
      >
        {isLive ? 'Stop live feed' : 'Start live feed'}
      </button>
    </div>
  )
}
