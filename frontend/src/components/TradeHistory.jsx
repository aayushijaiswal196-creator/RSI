import React, { useEffect, useState } from 'react'
import { fetchPnlSummary, fetchTrades } from '../api.js'
import { fmtBar, TZ_LABEL } from '../utils/time.js'

function fmt(n, d = 2) {
  if (n == null || Number.isNaN(n)) return '—'
  return Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })
}

export default function TradeHistory({ ticker, timeframe, liveTrades, startingCapital }) {
  const [trades, setTrades] = useState([])
  const [summary, setSummary] = useState(null)

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const [t, s] = await Promise.all([
          fetchTrades(ticker ? { ticker } : {}),
          fetchPnlSummary(ticker || undefined),
        ])
        if (!alive) return
        setTrades(t)
        setSummary(s)
      } catch (e) { /* ignore */ }
    }
    load()
    const id = setInterval(load, 15000)
    return () => { alive = false; clearInterval(id) }
  }, [ticker])

  const list = liveTrades && liveTrades.length ? liveTrades : trades

  // Compute simulated PnL from trades using starting capital fully allocated each entry.
  // Assumes all-in per trade; honest enough for a paper-trading dashboard.
  const closed = list.filter((t) => t.status === 'CLOSED' && t.pnl_pct != null)
  const wins = closed.filter((t) => (t.pnl ?? 0) > 0)
  const losses = closed.filter((t) => (t.pnl ?? 0) <= 0)
  const cumPct = closed.reduce((acc, t) => acc * (1 + (t.pnl_pct || 0) / 100), 1)
  const equity = (startingCapital || 0) * cumPct
  const pnlAbs = equity - (startingCapital || 0)
  const pnlPct = (cumPct - 1) * 100

  return (
    <>
      <div className="panel">
        <h2>PnL summary</h2>
        <div className="summary-grid">
          <div className="summary-tile">
            <div className="label">Equity</div>
            <div className="value">{fmt(equity, 2)}</div>
          </div>
          <div className="summary-tile">
            <div className="label">Net PnL</div>
            <div className={`value ${pnlAbs >= 0 ? 'pnl-pos' : 'pnl-neg'}`}>
              {fmt(pnlAbs, 2)} <span style={{ fontSize: 12 }}>({fmt(pnlPct, 2)}%)</span>
            </div>
          </div>
          <div className="summary-tile">
            <div className="label">Profitable</div>
            <div className="value pnl-pos">{wins.length}</div>
          </div>
          <div className="summary-tile">
            <div className="label">Losing</div>
            <div className="value pnl-neg">{losses.length}</div>
          </div>
          <div className="summary-tile">
            <div className="label">Win rate</div>
            <div className="value">{closed.length ? fmt((wins.length / closed.length) * 100, 1) : '—'}%</div>
          </div>
          <div className="summary-tile">
            <div className="label">Open / Total</div>
            <div className="value">{summary?.open_trades ?? 0} / {list.length}</div>
          </div>
        </div>
      </div>

      <div className="panel scroll" style={{ flex: 1, minHeight: 0 }}>
        <h2>Trade history <span style={{ color: 'var(--fg-dim)', fontSize: 9, marginLeft: 4 }}>· times in {TZ_LABEL}</span></h2>
        {list.length === 0 ? (
          <div style={{ fontSize: 12, color: 'var(--fg-dim)' }}>No trades yet.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Side</th>
                <th>Entry</th>
                <th>Exit</th>
                <th className="num">PnL%</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {list.map((t) => (
                <tr key={t.id}>
                  <td><span className={`pill ${t.side}`}>{t.side}</span></td>
                  <td>
                    <div>{fmt(t.entry_price, 4)}</div>
                    <div style={{ fontSize: 10, color: 'var(--fg-dim)' }}>{fmtBar(t.entry_time, t.timeframe || timeframe)}</div>
                  </td>
                  <td>
                    {t.exit_price != null ? (
                      <>
                        <div>{fmt(t.exit_price, 4)}</div>
                        <div style={{ fontSize: 10, color: 'var(--fg-dim)' }}>{fmtBar(t.exit_time, t.timeframe || timeframe)}</div>
                      </>
                    ) : '—'}
                  </td>
                  <td className={`num ${(t.pnl_pct ?? 0) >= 0 ? 'pnl-pos' : 'pnl-neg'}`}>
                    {t.pnl_pct == null ? '—' : `${fmt(t.pnl_pct, 2)}%`}
                  </td>
                  <td><span className={`pill ${t.status}`}>{t.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
