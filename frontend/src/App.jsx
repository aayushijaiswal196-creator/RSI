import React, { useEffect, useRef, useState } from 'react'
import Controls from './components/Controls.jsx'
import ChartPanel from './components/ChartPanel.jsx'
import TradeHistory from './components/TradeHistory.jsx'
import RecentTrades from './components/RecentTrades.jsx'
import Insights from './components/Insights.jsx'
import { analyze, openWebSocket } from './api.js'

const DEFAULT_STATE = {
  ticker: 'BTCUSDT',
  timeframe: '5m',
  lookback_bars: 500,
  stop_loss_pct: 2,        // default 2% — caps loss at ~2% of capital per trade
  target_pct: null,
  starting_capital: Number(localStorage.getItem('starting_capital')) || 10000,
  config: {
    rsi_length: 14,
    stoch_length: 14,
    k_smooth: 3,
    d_smooth: 3,
    overbought: 80,
    oversold: 20,
    lookback_extreme_bars: 3,
    use_ema_filter: true,
    ema_length: 200,
    use_volume_filter: false,
    volume_multiplier: 1.5,
    volume_lookback: 20,
    use_mtf_filter: false,
    mtf_higher_timeframe: null,
  },
}

export default function App() {
  const [state, setState] = useState(DEFAULT_STATE)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [wsStatus, setWsStatus] = useState('idle') // idle | connecting | live | error
  const wsRef = useRef(null)

  const onApply = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await analyze({
        ticker: state.ticker,
        timeframe: state.timeframe,
        lookback_bars: state.lookback_bars,
        config: state.config,
      })
      setData(res)
    } catch (e) {
      setError(e.message || String(e))
    } finally {
      setLoading(false)
    }
  }

  const stopLive = () => {
    if (wsRef.current) {
      try { wsRef.current.close() } catch {}
      wsRef.current = null
    }
    setWsStatus('idle')
  }

  const startLive = () => {
    stopLive()
    setWsStatus('connecting')
    setError(null)
    const ws = openWebSocket(
      {
        ticker: state.ticker,
        timeframe: state.timeframe,
        config: state.config,
        stop_loss_pct: state.stop_loss_pct,
        target_pct: state.target_pct,
      },
      (msg) => {
        if (msg.type === 'snapshot') {
          setWsStatus('live')
          setData(msg)
        } else if (msg.type === 'error') {
          setWsStatus('error')
          setError(msg.message)
        }
      },
      () => setWsStatus('error'),
    )
    ws.onclose = () => {
      if (wsRef.current === ws) {
        setWsStatus('idle')
        wsRef.current = null
      }
    }
    wsRef.current = ws
  }

  const toggleLive = () => (wsStatus === 'live' || wsStatus === 'connecting' ? stopLive() : startLive())

  useEffect(() => () => stopLive(), [])

  const isLive = wsStatus === 'live' || wsStatus === 'connecting'

  return (
    <div className="app">
      <header className="header">
        <h1>📈 RSI Strategy Dashboard</h1>
        <div className="status">
          <div className={`dot ${wsStatus === 'live' ? 'live' : wsStatus === 'error' ? 'error' : ''}`} />
          {wsStatus === 'live' && <span>Live · {state.ticker} · {state.timeframe}</span>}
          {wsStatus === 'connecting' && <span>Connecting…</span>}
          {wsStatus === 'idle' && <span>Idle</span>}
          {wsStatus === 'error' && <span>Connection error</span>}
        </div>
      </header>

      <main className="main">
        <div className="col">
          <Controls
            state={state}
            setState={setState}
            onApply={onApply}
            onLive={toggleLive}
            isLive={isLive}
            loading={loading}
          />
          <RecentTrades
            ticker={state.ticker}
            timeframe={state.timeframe}
            liveTrades={data?.trades}
          />
        </div>

        <div className="col center">
          {error && <div className="error-banner">{error}</div>}
          <ChartPanel data={data} />
          <Insights insight={data?.insight} />
        </div>

        <div className="col">
          <TradeHistory
            ticker={state.ticker}
            timeframe={state.timeframe}
            liveTrades={data?.trades}
            startingCapital={state.starting_capital}
          />
        </div>
      </main>

      <footer className="footer">
        <strong>Disclaimer:</strong> This tool is for educational purposes only. It is <strong>not financial advice</strong>.
        Past performance does not guarantee future results. Trade at your own risk.
      </footer>
    </div>
  )
}
